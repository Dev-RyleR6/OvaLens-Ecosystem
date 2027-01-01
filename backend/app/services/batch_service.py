from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple, Dict, Any
from uuid import UUID
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, or_, case
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
from app.models.breed import BreedModel
from app.models.session import CandlingSessionModel, CandlingStage
from app.models.scan import EggScanModel, FertilityClass
from app.models.settings import HatcherySettingsModel
from app.models.audit import AuditLogModel
from app.services.scan_metrics import scan_totals, review_condition
from app.core.session_metrics import session_metrics, total_scan_duration_seconds
from app.schemas.batch import (
    BatchCreate, BatchUpdate, BatchSummaryResponse,
    BatchAnalyticsResponse, BatchInventoryResponse, SessionSummaryItem, MilestoneCheckResponse, FinalizeHatchPayload
)
from app.core.exceptions import DuplicateEntityException, EntityNotFoundException, InvalidBatchStateTransitionException


class BatchService:
    @staticmethod
    def _ensure_registered_breed(db: Session, breed_code: str) -> None:
        exists = (
            db.query(BreedModel.breed_code)
            .filter(BreedModel.breed_code == breed_code, BreedModel.is_active == True)  # noqa: E712
            .first()
        )
        if not exists:
            raise InvalidBatchStateTransitionException(
                f"Breed '{breed_code}' is not registered or is inactive."
            )

    @staticmethod
    def register_edge_batch(db: Session, payload) -> BatchModel:
        """Create once by permanent Edge ID; conflicting retries never overwrite inventory."""
        BatchService._ensure_registered_breed(db, payload.breed)
        values = payload.model_dump(exclude={"device_id", "operator_name", "operator_id"})
        values.update(target_hatch_date=payload.set_date + timedelta(days=28),
                      current_stage=BatchStage.SETTING, status=BatchStatus.INCUBATING)
        inserted = db.execute(insert(BatchModel).values(**values).on_conflict_do_nothing()
                              .returning(BatchModel.batch_id)).scalar_one_or_none()
        batch = db.get(BatchModel, payload.batch_id)
        matches = batch is not None and all(getattr(batch, key) == getattr(payload, key)
            for key in ("batch_code", "breed", "incubator_id", "initial_egg_count", "set_date", "notes"))
        if not matches:
            db.rollback()
            raise DuplicateEntityException("Batch ID or code already exists with different details; saved Edge data must be reviewed.")
        if inserted:
            db.add(AuditLogModel(action="BATCH_CREATED", entity_type="BATCH", entity_id=batch.batch_id,
                details={"source": "EDGE", "device_id": payload.device_id, "operator_name": payload.operator_name,
                         "operator_id": str(payload.operator_id) if payload.operator_id else None}))
        db.commit()
        db.refresh(batch)
        return batch

    @staticmethod
    def _compute_milestone(set_date: datetime, current_stage: BatchStage) -> Tuple[int, Optional[str]]:
        now = datetime.now(timezone.utc)
        if set_date.tzinfo is None:
            set_date = set_date.replace(tzinfo=timezone.utc)
        elapsed = max(0, (now - set_date).days)
        
        alert = None
        if current_stage == BatchStage.SETTING and elapsed >= 10:
            alert = "CANDLING DUE: Day 10 Embryo Viability & Penoy Salvage"
        elif elapsed >= 28 and current_stage not in (BatchStage.HATCHED, BatchStage.COMPLETED):
            alert = "HATCH DUE: Day 28 Final Hatch Record Pending"

        return elapsed, alert

    @staticmethod
    def candling_status(current_stage: BatchStage, total_scanned: int) -> str:
        if current_stage in (BatchStage.DAY_10, BatchStage.HATCHED, BatchStage.COMPLETED):
            return "COMPLETED"
        if total_scanned > 0:
            return "PARTIAL"
        return "NOT_CANDLED"

    @staticmethod
    def create_batch(db: Session, payload: BatchCreate, user_id: Optional[UUID] = None) -> BatchModel:
        BatchService._ensure_registered_breed(db, payload.breed)
        code = payload.batch_code.strip()
        batch_id = code.upper().replace(" ", "-")
        # Guard both normalized batch_code and derived batch_id against case/delimiter collisions.
        existing = (
            db.query(BatchModel)
            .filter(or_(func.lower(BatchModel.batch_code) == code.lower(), BatchModel.batch_id == batch_id))
            .first()
        )
        if existing:
            raise DuplicateEntityException(f"Batch with code '{code}' already exists.")

        # Duck egg incubation is precisely 28 days
        target_hatch = payload.set_date + timedelta(days=28)

        batch = BatchModel(
            batch_id=batch_id,
            batch_code=code,
            breed=payload.breed,
            incubator_id=payload.incubator_id,
            initial_egg_count=payload.initial_egg_count,
            set_date=payload.set_date,
            target_hatch_date=target_hatch,
            current_stage=BatchStage.SETTING,
            status=BatchStatus.INCUBATING,
            notes=payload.notes,
            created_by=user_id
        )
        db.add(batch)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise DuplicateEntityException(f"Batch with code '{code}' already exists.")
        db.refresh(batch)
        return batch

    @staticmethod
    def get_batch(db: Session, batch_id: str) -> BatchModel:
        batch = db.query(BatchModel).filter(BatchModel.batch_id == batch_id).first()
        if not batch:
            raise EntityNotFoundException(f"Batch '{batch_id}' not found.")
        return batch

    @staticmethod
    def list_batches(
        db: Session,
        status: Optional[BatchStatus] = None,
        breed: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[BatchModel]:
        query = db.query(BatchModel)
        if status:
            query = query.filter(BatchModel.status == status)
        if breed:
            query = query.filter(BatchModel.breed == breed.strip().upper())
        return query.order_by(desc(BatchModel.set_date), BatchModel.batch_id).offset(offset).limit(limit).all()

    @staticmethod
    def list_batch_summaries(
        db: Session,
        status: Optional[BatchStatus] = None,
        breed: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[BatchSummaryResponse]:
        batches = BatchService.list_batches(db, status=status, breed=breed, limit=limit, offset=offset)
        if not batches:
            return []

        batch_ids = [b.batch_id for b in batches]
        review = review_condition()
        scan_rows = (
            db.query(
                EggScanModel.batch_id.label("batch_id"),
                func.count(EggScanModel.scan_id).label("scanned"),
                func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.FERTILE, 1), else_=0)), 0).label("fertile"),
                func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.INFERTILE, 1), else_=0)), 0).label("infertile"),
                func.coalesce(func.sum(case((review, 1), else_=0)), 0).label("manual_review"),
            )
            .filter(EggScanModel.batch_id.in_(batch_ids))
            .group_by(EggScanModel.batch_id)
            .all()
        )
        totals_by_batch = {row.batch_id: row for row in scan_rows}

        sessions_by_batch: Dict[str, List[CandlingSessionModel]] = defaultdict(list)
        for sess in db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id.in_(batch_ids)).all():
            sessions_by_batch[sess.batch_id].append(sess)

        summaries: List[BatchSummaryResponse] = []
        for batch in batches:
            row = totals_by_batch.get(batch.batch_id)
            total_scanned = int(row.scanned or 0) if row else 0
            fertile = int(row.fertile or 0) if row else 0
            infertile = int(row.infertile or 0) if row else 0
            manual_review = int(row.manual_review or 0) if row else 0
            fertility_rate = (fertile / total_scanned * 100.0) if total_scanned > 0 else 0.0
            hatchability_rate = (batch.hatched_count / batch.initial_egg_count * 100.0) if batch.initial_egg_count > 0 else 0.0
            elapsed, alert = BatchService._compute_milestone(batch.set_date, batch.current_stage)
            scan_duration = total_scan_duration_seconds(sessions_by_batch.get(batch.batch_id, []))
            summaries.append(
                BatchSummaryResponse(
                    batch_id=batch.batch_id,
                    batch_code=batch.batch_code,
                    breed=batch.breed,
                    incubator_id=batch.incubator_id,
                    initial_egg_count=batch.initial_egg_count,
                    set_date=batch.set_date,
                    target_hatch_date=batch.target_hatch_date,
                    current_stage=batch.current_stage,
                    status=batch.status,
                    hatched_count=batch.hatched_count,
                    unhatched_count=batch.unhatched_count,
                    total_scanned=total_scanned,
                    fertile_count=fertile,
                    infertile_count=infertile,
                    manual_review_count=manual_review,
                    fertility_rate=round(fertility_rate, 2),
                    hatchability_rate=round(hatchability_rate, 2),
                    total_scan_duration_seconds=scan_duration,
                    notes=batch.notes,
                    elapsed_days=elapsed,
                    milestone_alert=alert,
                    candling_status=BatchService.candling_status(batch.current_stage, total_scanned),
                    recheck_requested=bool(batch.recheck_requested),
                    recheck_reason=batch.recheck_reason,
                    recheck_requested_by=batch.recheck_requested_by,
                    recheck_requested_at=batch.recheck_requested_at,
                )
            )
        return summaries

    @staticmethod
    def update_batch(db: Session, batch_id: str, payload: BatchUpdate) -> BatchModel:
        batch = BatchService.get_batch(db, batch_id)
        if payload.incubator_id is not None:
            batch.incubator_id = payload.incubator_id
        if payload.notes is not None:
            batch.notes = payload.notes
        if payload.status is not None:
            batch.status = payload.status
        if payload.hatched_count is not None:
            if payload.hatched_count < 0 or payload.hatched_count > batch.initial_egg_count:
                raise InvalidBatchStateTransitionException("Hatched count must be between 0 and initial egg count.")
            batch.hatched_count = payload.hatched_count
        if payload.unhatched_count is not None:
            if payload.unhatched_count < 0:
                raise InvalidBatchStateTransitionException("Unhatched count cannot be negative.")
            batch.unhatched_count = payload.unhatched_count
        if batch.hatched_count + batch.unhatched_count > batch.initial_egg_count:
            raise InvalidBatchStateTransitionException(
                "Hatched and unhatched counts combined cannot exceed initial egg count."
            )

        db.commit()
        db.refresh(batch)
        return batch

    @staticmethod
    def advance_stage(db: Session, batch_id: str, stage: BatchStage) -> BatchModel:
        batch = BatchService.get_batch(db, batch_id)
        batch.current_stage = stage
        if stage in (BatchStage.HATCHED, BatchStage.COMPLETED):
            batch.status = BatchStatus.COMPLETED
        else:
            # Revert from CANDLING_DUE back to INCUBATING once stage advanced
            batch.status = BatchStatus.INCUBATING
        db.commit()
        db.refresh(batch)
        return batch

    @staticmethod
    def check_due_milestones(db: Session) -> MilestoneCheckResponse:
        active_batches = db.query(BatchModel).filter(
            BatchModel.status.in_([BatchStatus.INCUBATING, BatchStatus.CANDLING_DUE])
        ).all()

        updated = 0
        alerts = []

        for batch in active_batches:
            elapsed, alert = BatchService._compute_milestone(batch.set_date, batch.current_stage)
            if alert and batch.status != BatchStatus.CANDLING_DUE:
                batch.status = BatchStatus.CANDLING_DUE
                updated += 1
                alerts.append({
                    "batch_id": batch.batch_id,
                    "batch_code": batch.batch_code,
                    "elapsed_days": elapsed,
                    "alert": alert
                })
            elif not alert and batch.status == BatchStatus.CANDLING_DUE:
                batch.status = BatchStatus.INCUBATING
                updated += 1

        if updated > 0:
            db.commit()

        return MilestoneCheckResponse(
            evaluated_batches=len(active_batches),
            updated_batches=updated,
            alerts=alerts
        )

    @staticmethod
    def finalize_hatch(db: Session, batch_id: str, payload: FinalizeHatchPayload) -> BatchModel:
        batch = BatchService.get_batch(db, batch_id)
        
        if payload.hatched_count > batch.initial_egg_count:
            raise InvalidBatchStateTransitionException(
                f"Hatched count ({payload.hatched_count}) cannot exceed initial egg set count ({batch.initial_egg_count})."
            )

        batch.hatched_count = payload.hatched_count
        batch.unhatched_count = payload.unhatched_count if payload.unhatched_count is not None else (batch.initial_egg_count - payload.hatched_count)
        batch.current_stage = BatchStage.HATCHED
        batch.status = BatchStatus.COMPLETED
        if payload.notes:
            batch.notes = f"{batch.notes}\n[Final Hatch] {payload.notes}" if batch.notes else payload.notes

        db.commit()
        db.refresh(batch)
        return batch

    @staticmethod
    def delete_batch(db: Session, batch_id: str) -> bool:
        batch = BatchService.get_batch(db, batch_id)
        has_sessions = (
            db.query(CandlingSessionModel.session_id)
            .filter(CandlingSessionModel.batch_id == batch_id)
            .first()
            is not None
        )
        has_scans = (
            db.query(EggScanModel.scan_id)
            .filter(EggScanModel.batch_id == batch_id)
            .first()
            is not None
        )
        if has_sessions or has_scans:
            raise InvalidBatchStateTransitionException(
                f"Cannot delete batch '{batch_id}' because candling history exists; archive it instead."
            )
        db.delete(batch)
        db.commit()
        return True

    @staticmethod
    def get_batch_summary(db: Session, batch_id: str) -> BatchSummaryResponse:
        batch = BatchService.get_batch(db, batch_id)

        totals = scan_totals(db, batch_id=batch_id)

        total_scanned = totals.scanned or 0
        fertile = totals.fertile or 0
        infertile = totals.infertile or 0
        manual_review = totals.manual_review or 0

        fertility_rate = (fertile / total_scanned * 100.0) if total_scanned > 0 else 0.0
        hatchability_rate = (batch.hatched_count / batch.initial_egg_count * 100.0) if batch.initial_egg_count > 0 else 0.0

        elapsed, alert = BatchService._compute_milestone(batch.set_date, batch.current_stage)
        sessions = db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id == batch_id).all()
        scan_duration = total_scan_duration_seconds(sessions)

        return BatchSummaryResponse(
            batch_id=batch.batch_id,
            batch_code=batch.batch_code,
            breed=batch.breed,
            incubator_id=batch.incubator_id,
            initial_egg_count=batch.initial_egg_count,
            set_date=batch.set_date,
            target_hatch_date=batch.target_hatch_date,
            current_stage=batch.current_stage,
            status=batch.status,
            hatched_count=batch.hatched_count,
            unhatched_count=batch.unhatched_count,
            total_scanned=total_scanned,
            fertile_count=fertile,
            infertile_count=infertile,
            manual_review_count=manual_review,
            fertility_rate=round(fertility_rate, 2),
            hatchability_rate=round(hatchability_rate, 2),
            total_scan_duration_seconds=scan_duration,
            notes=batch.notes,
            elapsed_days=elapsed,
            milestone_alert=alert,
            candling_status=BatchService.candling_status(batch.current_stage, total_scanned),
            recheck_requested=bool(batch.recheck_requested),
            recheck_reason=batch.recheck_reason,
            recheck_requested_by=batch.recheck_requested_by,
            recheck_requested_at=batch.recheck_requested_at,
        )

    @staticmethod
    def get_batch_deep_analytics(db: Session, batch_id: str) -> BatchAnalyticsResponse:
        batch = BatchService.get_batch(db, batch_id)
        settings = db.query(HatcherySettingsModel).first()
        penoy_price = float(settings.penoy_unit_price_php) if settings else 14.00
        duckling_price = float(settings.duckling_unit_price_php) if settings else 40.00
        kwh_rate = float(settings.electricity_kwh_rate_php) if settings else 12.50
        kwh_per_egg = float(settings.kwh_saved_per_culled_egg) if settings else 0.2000

        # Day 10 primary stats
        d10_stats = scan_totals(db, batch_id=batch_id)

        d10_tot = d10_stats.scanned or 0
        d10_fer = d10_stats.fertile or 0
        d10_inf = d10_stats.infertile or 0
        d10_rev = d10_stats.manual_review or 0
        d10_rate = (d10_fer / d10_tot * 100.0) if d10_tot > 0 else 0.0

        # Financial values
        penoy_val = d10_inf * penoy_price
        power_saved = d10_inf * (kwh_rate * kwh_per_egg)
        duckling_rev = batch.hatched_count * duckling_price
        hatch_rate = (batch.hatched_count / batch.initial_egg_count * 100.0) if batch.initial_egg_count > 0 else 0.0

        # Candling runs
        sessions = (
            db.query(CandlingSessionModel)
            .filter(CandlingSessionModel.batch_id == batch_id)
            .order_by(CandlingSessionModel.set_number.asc(), CandlingSessionModel.started_at.asc())
            .all()
        )
        session_items = []
        for s in sessions:
            recorded = scan_totals(db, session_id=s.session_id)
            f_rate = (recorded.fertile / recorded.scanned * 100.0) if recorded.scanned else 0.0
            session_items.append(SessionSummaryItem(
                session_id=s.session_id,
                stage=s.stage.value,
                set_number=int(s.set_number or 1),
                operator_name=s.operator_name,
                operator_id=s.operator_id,
                started_at=s.started_at,
                ended_at=s.ended_at,
                **session_metrics(s.started_at, s.ended_at, recorded.scanned),
                total_scanned=recorded.scanned,
                fertile_count=recorded.fertile,
                infertile_count=recorded.infertile,
                manual_review_count=recorded.manual_review,
                fertility_rate=round(f_rate, 2),
                avg_inference_ms=float(recorded.avg_inference_ms)
            ))

        elapsed, _ = BatchService._compute_milestone(batch.set_date, batch.current_stage)
        scan_duration = total_scan_duration_seconds(sessions)

        return BatchAnalyticsResponse(
            batch_id=batch.batch_id,
            batch_code=batch.batch_code,
            breed=batch.breed,
            incubator_id=batch.incubator_id,
            initial_egg_count=batch.initial_egg_count,
            set_date=batch.set_date,
            target_hatch_date=batch.target_hatch_date,
            current_stage=batch.current_stage,
            status=batch.status,
            elapsed_days=elapsed,
            total_scanned_day_10=d10_tot,
            fertile_day_10=d10_fer,
            infertile_penoy_day_10=d10_inf,
            manual_review_day_10=d10_rev,
            day_10_fertility_rate=round(d10_rate, 2),
            penoy_salvage_value_php=round(penoy_val, 2),
            electricity_saved_php=round(power_saved, 2),
            projected_duckling_revenue_php=round(duckling_rev, 2),
            hatched_count=batch.hatched_count,
            unhatched_count=batch.unhatched_count,
            actual_hatchability_rate=round(hatch_rate, 2),
            total_scan_duration_seconds=scan_duration,
            sessions=session_items
        )

    @staticmethod
    def get_batch_inventory(db: Session, batch_id: str) -> BatchInventoryResponse:
        batch = BatchService.get_batch(db, batch_id)
        totals = scan_totals(db, batch_id=batch_id)
        total_scanned = int(totals.scanned or 0)
        fertile = int(totals.fertile or 0)
        infertile = int(totals.infertile or 0)
        manual_review = int(totals.manual_review or 0)

        overridden_count = int(
            db.query(func.count(EggScanModel.scan_id))
            .filter(EggScanModel.batch_id == batch_id, EggScanModel.is_overridden == True)  # noqa: E712
            .scalar()
            or 0
        )
        photos_count = int(
            db.query(func.count(EggScanModel.scan_id))
            .filter(
                EggScanModel.batch_id == batch_id,
                or_(EggScanModel.image_url.isnot(None), EggScanModel.thumbnail_url.isnot(None)),
            )
            .scalar()
            or 0
        )
        session_count = int(
            db.query(func.count(CandlingSessionModel.session_id))
            .filter(CandlingSessionModel.batch_id == batch_id)
            .scalar()
            or 0
        )

        unscanned_or_variance = max(0, batch.initial_egg_count - total_scanned)
        repeat_scan_excess = max(0, total_scanned - batch.initial_egg_count)
        proof_coverage_pct = round((photos_count / total_scanned) * 100.0, 1) if total_scanned > 0 else 0.0
        hatch_unaccounted_variance = (
            max(0, fertile - (batch.hatched_count + batch.unhatched_count))
            if batch.current_stage in (BatchStage.HATCHED, BatchStage.COMPLETED)
            else 0
        )

        return BatchInventoryResponse(
            batch_id=batch.batch_id,
            batch_code=batch.batch_code,
            breed=batch.breed,
            incubator_id=batch.incubator_id,
            current_stage=batch.current_stage,
            status=batch.status,
            initial_egg_count=batch.initial_egg_count,
            total_scanned=total_scanned,
            fertile_count=fertile,
            infertile_count=infertile,
            manual_review_count=manual_review,
            overridden_count=overridden_count,
            photos_recorded_count=photos_count,
            proof_coverage_pct=proof_coverage_pct,
            unscanned_or_variance=unscanned_or_variance,
            repeat_scan_excess=repeat_scan_excess,
            penoy_salvaged_count=infertile,
            fertile_retained_count=fertile,
            hatched_count=batch.hatched_count,
            unhatched_count=batch.unhatched_count,
            hatch_unaccounted_variance=hatch_unaccounted_variance,
            session_count=session_count,
            recheck_requested=bool(batch.recheck_requested),
            recheck_reason=batch.recheck_reason,
            recheck_requested_by=batch.recheck_requested_by,
            recheck_requested_at=batch.recheck_requested_at,
        )

    @staticmethod
    def set_batch_recheck(
        db: Session,
        batch_id: str,
        action: str,
        reason: Optional[str],
        actor_email: str,
        actor_id: Optional[UUID],
    ) -> BatchModel:
        batch = BatchService.get_batch(db, batch_id)
        now = datetime.now(timezone.utc)
        clean_reason = reason.strip() if reason and reason.strip() else None
        if action == "REQUEST":
            batch.recheck_requested = True
            batch.recheck_reason = clean_reason or "Operator/manager requested classification double-check"
            batch.recheck_requested_by = actor_email
            batch.recheck_requested_at = now
            audit_action = "BATCH_RECHECK_REQUESTED"
        else:
            batch.recheck_requested = False
            batch.recheck_reason = clean_reason
            audit_action = "BATCH_RECHECK_RESOLVED"

        db.add(
            AuditLogModel(
                user_id=actor_id,
                action=audit_action,
                entity_type="BATCH",
                entity_id=batch_id,
                details={"action": action, "reason": batch.recheck_reason, "actor": actor_email},
            )
        )
        db.commit()
        db.refresh(batch)
        return batch

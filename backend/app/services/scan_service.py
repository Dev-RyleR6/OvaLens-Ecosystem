from collections import defaultdict
from typing import List, Optional
from uuid import UUID
from datetime import datetime, timezone
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, case
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.models.batch import BatchModel
from app.models.device import DeviceModel
from app.models.scan import EggScanModel, FertilityClass, RoutingAction
from app.models.session import CandlingSessionModel, CandlingStage
from app.schemas.scan import ScanSyncPayload, ScanSyncResponse
from app.core.exceptions import DuplicateEntityException, EntityNotFoundException, OvaLensAPIException


def allocate_batch_set_number(
    db: Session, batch_id: str, requested_set: Optional[int] = None
) -> int:
    """Assign a unique per-batch set number, resolving offline collisions cleanly."""
    db.query(BatchModel.batch_id).filter(BatchModel.batch_id == batch_id).with_for_update().first()
    existing_sets = {
        int(row[0])
        for row in db.query(CandlingSessionModel.set_number)
        .filter(CandlingSessionModel.batch_id == batch_id)
        .all()
        if row[0] is not None
    }
    if requested_set is not None and requested_set >= 1 and requested_set not in existing_sets:
        return int(requested_set)
    return (max(existing_sets) if existing_sets else 0) + 1


class ScanService:
    @staticmethod
    def sync_scans(db: Session, payload: ScanSyncPayload) -> ScanSyncResponse:
        if not payload.scans:
            return ScanSyncResponse(total_received=0, synced_count=0, duplicates_ignored=0)

        grouped = defaultdict(list)
        for item in payload.scans:
            grouped[item.session_id].append(item)

        sessions_by_id = {
            s.session_id: s
            for s in db.query(CandlingSessionModel)
            .filter(CandlingSessionModel.session_id.in_(list(grouped.keys())))
            .with_for_update()
            .all()
        }

        fallback_device = None
        if len(sessions_by_id) < len(grouped):
            fallback_device = (
                db.get(DeviceModel, "STATION-01-RP5")
                or db.query(DeviceModel).order_by(DeviceModel.created_at.asc()).first()
            )
            if fallback_device is None:
                raise OvaLensAPIException(
                    "Cannot provision candling session without a registered Edge device.",
                    status_code=422,
                    error_code="DEVICE_REQUIRED",
                )

        batch_ids = {item.batch_id for item in payload.scans}
        existing_batches = {
            b.batch_id
            for b in db.query(BatchModel.batch_id).filter(BatchModel.batch_id.in_(list(batch_ids))).all()
        }

        for session_id, items in grouped.items():
            expected_batch_id = items[0].batch_id
            if any(item.batch_id != expected_batch_id for item in items):
                raise OvaLensAPIException(
                    "All scans for a session must reference the same batch_id.",
                    status_code=422,
                    error_code="SESSION_BATCH_MISMATCH",
                )
            session = sessions_by_id.get(session_id)
            if session is None:
                if expected_batch_id not in existing_batches:
                    raise EntityNotFoundException(f"Batch '{expected_batch_id}' not found.")
                earliest_scan = min(item.scanned_at for item in items)
                assigned_set = allocate_batch_set_number(db, expected_batch_id, None)
                session = CandlingSessionModel(
                    session_id=session_id,
                    batch_id=expected_batch_id,
                    device_id=fallback_device.device_id,
                    stage=CandlingStage.DAY_10,
                    set_number=assigned_set,
                    operator_name="Edge Conveyor Operator",
                    started_at=earliest_scan,
                )
                db.add(session)
                sessions_by_id[session_id] = session
            elif session.batch_id != expected_batch_id:
                raise OvaLensAPIException(
                    f"Scan batch_id '{expected_batch_id}' does not match session batch '{session.batch_id}'.",
                    status_code=422,
                    error_code="SESSION_BATCH_MISMATCH",
                )
        db.flush()

        # Prepare scan records
        values_to_insert = [
            {
                "scan_id": item.scan_id,
                "session_id": item.session_id,
                "batch_id": item.batch_id,
                "sequence_number": item.sequence_number,
                "final_class": item.final_class,
                "confidence": item.confidence,
                "inference_ms": item.inference_ms,
                "routing_action": item.routing_action,
                "image_url": item.image_url,
                "detections": item.detections,
                "cradle_index": getattr(item, "cradle_index", None),
                "aspect_ratio": getattr(item, "aspect_ratio", None),
                "vascular_index": getattr(item, "vascular_index", None),
                "scanned_at": item.scanned_at
            }
            for item in payload.scans
        ]

        # Detect intra-payload sequence conflicts across distinct scan_ids before SQL insert
        seen_seq = {}
        for item in payload.scans:
            key = (item.session_id, item.sequence_number)
            prior_scan_id = seen_seq.get(key)
            if prior_scan_id is not None and prior_scan_id != item.scan_id:
                raise DuplicateEntityException(
                    f"Conflicting scan sequence #{item.sequence_number} within session '{item.session_id}'."
                )
            seen_seq[key] = item.scan_id

        # PostgreSQL Atomic Idempotent Insert (ON CONFLICT DO NOTHING on scan_id)
        stmt = insert(EggScanModel).values(values_to_insert)
        stmt = stmt.on_conflict_do_nothing(index_elements=["scan_id"]).returning(EggScanModel.scan_id)
        try:
            inserted_ids = db.execute(stmt).scalars().all()
        except IntegrityError:
            db.rollback()
            raise DuplicateEntityException(
                "Conflicting scan sequence number detected within the same session/set."
            )
        synced_count = len(inserted_ids)
        duplicates_ignored = len(payload.scans) - synced_count

        # Recalculate and update session rollup totals atomically for every affected session
        aggregates = (
            db.query(
                EggScanModel.session_id.label("session_id"),
                func.count(EggScanModel.scan_id).label("total"),
                func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.FERTILE, 1), else_=0)), 0).label("fertile"),
                func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.INFERTILE, 1), else_=0)), 0).label("infertile"),
                func.coalesce(func.sum(case((EggScanModel.routing_action == RoutingAction.MANUAL_REVIEW, 1), else_=0)), 0).label("manual_review"),
                func.coalesce(func.avg(EggScanModel.inference_ms), 0.0).label("avg_lat"),
            )
            .filter(EggScanModel.session_id.in_(list(sessions_by_id.keys())))
            .group_by(EggScanModel.session_id)
            .all()
        )
        for agg in aggregates:
            target_session = sessions_by_id.get(agg.session_id)
            if target_session is not None:
                target_session.total_scanned = agg.total or 0
                target_session.fertile_count = agg.fertile or 0
                target_session.infertile_count = agg.infertile or 0
                target_session.manual_review_count = agg.manual_review or 0
                target_session.avg_inference_ms = round(float(agg.avg_lat or 0.0), 2)

        db.commit()

        return ScanSyncResponse(
            status="success",
            total_received=len(payload.scans),
            synced_count=synced_count,
            duplicates_ignored=duplicates_ignored,
            session_id=payload.scans[0].session_id
        )

    @staticmethod
    def override_scan(
        db: Session,
        scan_id: UUID,
        final_class: FertilityClass,
        reason: str = None,
        user_id: UUID = None,
        ip_address: str = None,
    ) -> EggScanModel:
        from app.models.audit import AuditLogModel

        scan = db.query(EggScanModel).filter(EggScanModel.scan_id == scan_id).first()
        if not scan:
            raise EntityNotFoundException(f"Scan '{scan_id}' not found.")

        previous_class = scan.final_class
        scan.final_class = final_class
        scan.routing_action = RoutingAction.ACCEPT if final_class == FertilityClass.FERTILE else RoutingAction.REJECT
        scan.is_overridden = True
        scan.override_reason = reason or "Operator visual review"
        scan.overridden_at = datetime.now(timezone.utc)
        db.flush()

        # Record immutable audit log
        audit = AuditLogModel(
            user_id=user_id,
            action="MANUAL_CLASSIFICATION_OVERRIDE",
            entity_type="SCAN",
            entity_id=str(scan_id),
            details={
                "previous_class": previous_class.value if hasattr(previous_class, "value") else str(previous_class),
                "new_class": final_class.value if hasattr(final_class, "value") else str(final_class),
                "reason": reason or "Operator visual review",
                "batch_id": scan.batch_id,
                "sequence_number": scan.sequence_number,
            },
            ip_address=ip_address,
        )
        db.add(audit)

        # Recalculate parent session rollup counters
        aggregates = db.query(
            func.count(EggScanModel.scan_id).label("total"),
            func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.FERTILE, 1), else_=0)), 0).label("fertile"),
            func.coalesce(func.sum(case((EggScanModel.final_class == FertilityClass.INFERTILE, 1), else_=0)), 0).label("infertile"),
            func.coalesce(func.sum(case((EggScanModel.routing_action == RoutingAction.MANUAL_REVIEW, 1), else_=0)), 0).label("manual_review"),
            func.coalesce(func.avg(EggScanModel.inference_ms), 0.0).label("avg_lat")
        ).filter(EggScanModel.session_id == scan.session_id).first()

        session = db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == scan.session_id).first()
        if session and aggregates:
            session.total_scanned = aggregates.total or 0
            session.fertile_count = aggregates.fertile or 0
            session.infertile_count = aggregates.infertile or 0
            session.manual_review_count = aggregates.manual_review or 0
            session.avg_inference_ms = round(float(aggregates.avg_lat or 0.0), 2)

        db.commit()
        return (
            db.query(EggScanModel)
            .options(joinedload(EggScanModel.session))
            .filter(EggScanModel.scan_id == scan_id)
            .first()
        )

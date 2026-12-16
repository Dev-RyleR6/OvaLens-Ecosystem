from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from uuid import UUID, uuid4
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.batch import BatchModel, BatchStage, BatchStatus
from app.models.device import DeviceModel, DeviceStatus
from app.models.notification import NotificationReadModel, OperationalAlertModel
from app.models.scan import EggScanModel, FertilityClass, RoutingAction
from app.models.session import CandlingSessionModel
from app.models.settings import HatcherySettingsModel
from app.schemas.notification import AdaptNotificationCreate, NotificationFeedResponse, NotificationItem

FARM_TIMEZONE = timezone(timedelta(hours=8))
SEVERITY_RANK: Dict[str, int] = {"error": 0, "warning": 1, "info": 2}
STALE_HEARTBEAT_SECONDS = 90
OPEN_SHIFT_ALERT_HOURS = 4


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class NotificationService:
    """Builds derived and Adapt operational notifications with persistent read state."""

    @staticmethod
    def _build_items(db: Session, now: datetime) -> List[NotificationItem]:
        items: List[NotificationItem] = []

        settings_row = db.query(HatcherySettingsModel).first()
        offline_timeout_s = int(getattr(settings_row, "device_offline_timeout_seconds", STALE_HEARTBEAT_SECONDS) or STALE_HEARTBEAT_SECONDS)
        low_fertility_threshold = float(getattr(settings_row, "low_fertility_alert_threshold", 60.0) or 60.0)
        high_review_threshold = float(getattr(settings_row, "high_review_rate_alert_threshold", 20.0) or 20.0)
        grace_days = int(getattr(settings_row, "overdue_grace_days", 1) or 1)

        # 1. Batch incubation milestones, unusual defects, recheck flags & overdue reminders
        active_batches = (
            db.query(BatchModel)
            .filter(BatchModel.status.in_([BatchStatus.INCUBATING, BatchStatus.CANDLING_DUE]))
            .order_by(BatchModel.set_date.asc())
            .all()
        )
        active_batch_ids = [b.batch_id for b in active_batches]
        scan_stats_by_batch: Dict[str, tuple[int, int, int]] = {}
        if active_batch_ids:
            for batch_id, total_cnt, fertile_cnt, review_cnt in (
                db.query(
                    EggScanModel.batch_id,
                    func.count(EggScanModel.scan_id),
                    func.count(EggScanModel.scan_id).filter(EggScanModel.final_class == FertilityClass.FERTILE),
                    func.count(EggScanModel.scan_id).filter(EggScanModel.routing_action == RoutingAction.MANUAL_REVIEW),
                )
                .filter(EggScanModel.batch_id.in_(active_batch_ids))
                .group_by(EggScanModel.batch_id)
                .all()
            ):
                scan_stats_by_batch[batch_id] = (int(total_cnt or 0), int(fertile_cnt or 0), int(review_cnt or 0))

        for batch in active_batches:
            set_dt = _ensure_utc(batch.set_date)
            elapsed = max(0, (now - set_dt).days)
            scanned_count, fertile_count, review_count = scan_stats_by_batch.get(batch.batch_id, (0, 0, 0))

            if batch.current_stage == BatchStage.SETTING and elapsed >= 10:
                if scanned_count > 0:
                    items.append(
                        NotificationItem(
                            notification_id=f"milestone:day10_incomplete:{batch.batch_id}",
                            category="MILESTONE",
                            severity="warning",
                            title=f"Day 10 candling incomplete: {batch.batch_code}",
                            message=(
                                f"{scanned_count:,} of {batch.initial_egg_count:,} eggs scanned in "
                                f"{batch.incubator_id} (Day {elapsed} of 28) — confirmation pending."
                            ),
                            href=f"/batches?batch={batch.batch_id}",
                            entity_id=batch.batch_id,
                            created_at=set_dt + timedelta(days=10),
                        )
                    )
                elif elapsed >= 10 + grace_days:
                    items.append(
                        NotificationItem(
                            notification_id=f"accountability:candling_overdue:{batch.batch_id}",
                            category="ACCOUNTABILITY",
                            severity="error",
                            title=f"Missed candling task: {batch.batch_code}",
                            message=(
                                f"Day 10 candling is {elapsed - 10} day(s) overdue in {batch.incubator_id} "
                                f"with 0 of {batch.initial_egg_count:,} eggs scanned."
                            ),
                            href=f"/batches?batch={batch.batch_id}",
                            entity_id=batch.batch_id,
                            created_at=set_dt + timedelta(days=10 + grace_days),
                        )
                    )
                else:
                    items.append(
                        NotificationItem(
                            notification_id=f"milestone:day10_due:{batch.batch_id}",
                            category="MILESTONE",
                            severity="warning",
                            title=f"Day 10 candling due: {batch.batch_code}",
                            message=(
                                f"{batch.initial_egg_count:,} eggs in {batch.incubator_id} "
                                f"(Day {elapsed} of 28)."
                            ),
                            href=f"/batches?batch={batch.batch_id}",
                            entity_id=batch.batch_id,
                            created_at=set_dt + timedelta(days=10),
                        )
                    )
            elif batch.current_stage == BatchStage.SETTING and 1 <= (10 - elapsed) <= 7:
                days_left = 10 - elapsed
                candling_date = (set_dt.astimezone(FARM_TIMEZONE) + timedelta(days=10)).strftime("%b %d")
                unit = "day" if days_left == 1 else "days"
                items.append(
                    NotificationItem(
                        notification_id=f"milestone:day10_upcoming:{batch.batch_id}",
                        category="MILESTONE",
                        severity="info",
                        title=f"Day 10 candling in {days_left} {unit}: {batch.batch_code}",
                        message=(
                            f"{batch.initial_egg_count:,} eggs in {batch.incubator_id} · "
                            f"Scheduled {candling_date}."
                        ),
                        href=f"/batches?batch={batch.batch_id}",
                        entity_id=batch.batch_id,
                        created_at=_ensure_utc(batch.created_at) if batch.created_at else set_dt,
                    )
                )

            if elapsed >= 28 and batch.current_stage not in (BatchStage.HATCHED, BatchStage.COMPLETED):
                overdue_hatch = elapsed >= 28 + grace_days
                items.append(
                    NotificationItem(
                        notification_id=f"{'accountability:hatch_overdue' if overdue_hatch else 'milestone:hatch_due'}:{batch.batch_id}",
                        category="ACCOUNTABILITY" if overdue_hatch else "MILESTONE",
                        severity="error" if overdue_hatch else "warning",
                        title=f"{'Missed Day 28 hatch entry' if overdue_hatch else 'Day 28 hatch record due'}: {batch.batch_code}",
                        message=f"Finalize Day 28 hatch counts for {batch.batch_code} ({batch.incubator_id}).",
                        href=f"/batches?batch={batch.batch_id}",
                        entity_id=batch.batch_id,
                        created_at=set_dt + timedelta(days=28),
                    )
                )

            if scanned_count >= 10:
                fertility_pct = (fertile_count / scanned_count) * 100.0
                if fertility_pct < low_fertility_threshold:
                    items.append(
                        NotificationItem(
                            notification_id=f"defect:low_fertility:{batch.batch_id}",
                            category="DEFECT",
                            severity="warning",
                            title=f"Unusual fertility drop: {batch.batch_code}",
                            message=(
                                f"Measured fertility is {fertility_pct:.1f}% across {scanned_count:,} scans "
                                f"(below {low_fertility_threshold:.0f}% threshold)."
                            ),
                            href=f"/batches?batch={batch.batch_id}",
                            entity_id=batch.batch_id,
                            created_at=_ensure_utc(batch.updated_at) if batch.updated_at else now,
                        )
                    )
                review_pct = (review_count / scanned_count) * 100.0
                if review_pct >= high_review_threshold:
                    items.append(
                        NotificationItem(
                            notification_id=f"defect:high_review:{batch.batch_id}",
                            category="DEFECT",
                            severity="warning",
                            title=f"High defect/uncertain scan rate: {batch.batch_code}",
                            message=(
                                f"{review_pct:.1f}% of scans ({review_count:,}/{scanned_count:,}) require manual review "
                                f"(threshold {high_review_threshold:.0f}%)."
                            ),
                            href="/scans?review=1",
                            entity_id=batch.batch_id,
                            created_at=_ensure_utc(batch.updated_at) if batch.updated_at else now,
                        )
                    )

            if batch.recheck_requested:
                items.append(
                    NotificationItem(
                        notification_id=f"review:recheck:{batch.batch_id}",
                        category="REVIEW",
                        severity="warning",
                        title=f"Double-check requested: {batch.batch_code}",
                        message=batch.recheck_reason or "Classification retry pass requested before finalizing.",
                        href=f"/batches?batch={batch.batch_id}",
                        entity_id=batch.batch_id,
                        created_at=_ensure_utc(batch.recheck_requested_at) if batch.recheck_requested_at else now,
                    )
                )

        # 2. Stalled open candling shifts (missed sign-off / inactivity accountability)
        stale_cutoff = now - timedelta(hours=OPEN_SHIFT_ALERT_HOURS)
        open_sessions = (
            db.query(CandlingSessionModel)
            .filter(
                CandlingSessionModel.ended_at.is_(None),
                CandlingSessionModel.started_at < stale_cutoff,
            )
            .order_by(CandlingSessionModel.started_at.asc())
            .all()
        )
        for sess in open_sessions:
            started_utc = _ensure_utc(sess.started_at)
            hours_open = max(OPEN_SHIFT_ALERT_HOURS, int((now - started_utc).total_seconds() // 3600))
            items.append(
                NotificationItem(
                    notification_id=f"accountability:open_shift:{sess.session_id}",
                    category="ACCOUNTABILITY",
                    severity="warning",
                    title=f"Unclosed shift by {sess.operator_name}",
                    message=f"Session on {sess.device_id} for {sess.batch_id} has remained open for {hours_open}h.",
                    href=f"/batches?batch={sess.batch_id}",
                    entity_id=str(sess.session_id),
                    created_at=started_utc,
                )
            )

        # 3. Pending manual-review scans
        pending_count, latest_review_at = (
            db.query(
                func.count(EggScanModel.scan_id),
                func.max(EggScanModel.scanned_at),
            )
            .filter(
                EggScanModel.routing_action == RoutingAction.MANUAL_REVIEW,
                EggScanModel.is_overridden == False,  # noqa: E712
            )
            .one()
        )
        if pending_count and pending_count > 0:
            noun = "scan awaits" if pending_count == 1 else "scans await"
            items.append(
                NotificationItem(
                    notification_id=f"review:pending:{pending_count}",
                    category="REVIEW",
                    severity="warning",
                    title=f"{pending_count:,} {noun} manual review",
                    message="Low-confidence or unsynchronized captures require operator verification.",
                    href="/scans?review=1",
                    entity_id=None,
                    created_at=_ensure_utc(latest_review_at) if latest_review_at else now,
                )
            )

        # 4. Edge sorter station faults & offline/stale heartbeats
        devices = db.query(DeviceModel).order_by(DeviceModel.created_at.desc()).all()
        for device in devices:
            hb = _ensure_utc(device.last_heartbeat) if device.last_heartbeat else None
            if device.status == DeviceStatus.ERROR:
                items.append(
                    NotificationItem(
                        notification_id=f"device:error:{device.device_id}",
                        category="DEVICE",
                        severity="error",
                        title=f"Sorter fault on {device.device_name}",
                        message=f"Station {device.device_id} reported ERROR status.",
                        href="/devices",
                        entity_id=device.device_id,
                        created_at=hb or (_ensure_utc(device.created_at) if device.created_at else now),
                    )
                )
            elif device.status in (DeviceStatus.ONLINE, DeviceStatus.SCANNING) and (
                hb is None or (now - hb).total_seconds() > offline_timeout_s
            ):
                items.append(
                    NotificationItem(
                        notification_id=f"device:stale:{device.device_id}",
                        category="DEVICE",
                        severity="warning",
                        title=f"Station offline: {device.device_name}",
                        message=f"No heartbeat received from {device.device_id} in over {offline_timeout_s}s.",
                        href="/devices",
                        entity_id=device.device_id,
                        created_at=hb or (_ensure_utc(device.created_at) if device.created_at else now),
                    )
                )

        # 5. Persistent Adapt / custom operational alerts
        adapt_rows = (
            db.query(OperationalAlertModel)
            .filter(OperationalAlertModel.is_active == True)  # noqa: E712
            .order_by(OperationalAlertModel.created_at.desc())
            .all()
        )
        for row in adapt_rows:
            items.append(
                NotificationItem(
                    notification_id=row.alert_id,
                    category=row.category if row.category in {"MILESTONE", "REVIEW", "DEVICE", "DEFECT", "ACCOUNTABILITY", "ADAPT"} else "ADAPT",
                    severity=row.severity if row.severity in {"info", "warning", "error"} else "warning",
                    title=row.title,
                    message=row.message,
                    href=row.href or "/",
                    entity_id=row.entity_id,
                    created_at=_ensure_utc(row.created_at),
                )
            )

        items.sort(key=lambda item: (SEVERITY_RANK.get(item.severity, 9), -item.created_at.timestamp()))
        return items

    @staticmethod
    def get_feed(db: Session, user_id: UUID) -> NotificationFeedResponse:
        now = datetime.now(timezone.utc)
        items = NotificationService._build_items(db, now)
        if not items:
            return NotificationFeedResponse(items=[], unread_count=0, total_count=0, generated_at=now)

        keys = [item.notification_id for item in items]
        read_keys = {
            row[0]
            for row in db.query(NotificationReadModel.notification_key)
            .filter(
                NotificationReadModel.user_id == user_id,
                NotificationReadModel.notification_key.in_(keys),
            )
            .all()
        }

        unread_count = 0
        for item in items:
            item.is_read = item.notification_id in read_keys
            if not item.is_read:
                unread_count += 1

        return NotificationFeedResponse(
            items=items,
            unread_count=unread_count,
            total_count=len(items),
            generated_at=now,
        )

    @staticmethod
    def get_adapt_feed(db: Session, user_id: Optional[UUID] = None) -> NotificationFeedResponse:
        if user_id is not None:
            return NotificationService.get_feed(db, user_id)
        now = datetime.now(timezone.utc)
        items = NotificationService._build_items(db, now)
        return NotificationFeedResponse(
            items=items,
            unread_count=len(items),
            total_count=len(items),
            generated_at=now,
        )

    @staticmethod
    def upsert_adapt_alert(db: Session, payload: AdaptNotificationCreate) -> OperationalAlertModel:
        alert_id = (payload.alert_id or f"adapt:{uuid4().hex[:12]}").strip()
        existing = db.query(OperationalAlertModel).filter(OperationalAlertModel.alert_id == alert_id).first()
        now = datetime.now(timezone.utc)
        if existing:
            existing.category = payload.category
            existing.severity = payload.severity
            existing.title = payload.title
            existing.message = payload.message
            existing.href = payload.href
            existing.entity_id = payload.entity_id
            existing.source = payload.source
            existing.is_active = True
            existing.resolved_at = None
            existing.created_at = now
            row = existing
        else:
            row = OperationalAlertModel(
                alert_id=alert_id,
                category=payload.category,
                severity=payload.severity,
                title=payload.title,
                message=payload.message,
                href=payload.href,
                entity_id=payload.entity_id,
                source=payload.source,
                is_active=True,
                created_at=now,
            )
            db.add(row)
        db.commit()
        db.refresh(row)
        return row

    @staticmethod
    def resolve_adapt_alert(db: Session, alert_id: str) -> Optional[OperationalAlertModel]:
        row = db.query(OperationalAlertModel).filter(OperationalAlertModel.alert_id == alert_id).first()
        if not row:
            return None
        row.is_active = False
        row.resolved_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        return row

    @staticmethod
    def mark_read(db: Session, user_id: UUID, notification_key: str) -> int:
        if notification_key.startswith("review:pending:"):
            db.query(NotificationReadModel).filter(
                NotificationReadModel.user_id == user_id,
                NotificationReadModel.notification_key.like("review:pending:%"),
                NotificationReadModel.notification_key != notification_key,
            ).delete(synchronize_session=False)
        stmt = (
            pg_insert(NotificationReadModel)
            .values(user_id=user_id, notification_key=notification_key)
            .on_conflict_do_nothing(constraint="uq_notification_read_user_key")
        )
        res = db.execute(stmt)
        db.commit()
        return int(res.rowcount or 0)

    @staticmethod
    def mark_all_read(db: Session, user_id: UUID) -> int:
        now = datetime.now(timezone.utc)
        items = NotificationService._build_items(db, now)
        if not items:
            db.query(NotificationReadModel).filter(
                NotificationReadModel.user_id == user_id
            ).delete(synchronize_session=False)
            db.commit()
            return 0
        active_keys = [item.notification_id for item in items]
        db.query(NotificationReadModel).filter(
            NotificationReadModel.user_id == user_id,
            ~NotificationReadModel.notification_key.in_(active_keys),
        ).delete(synchronize_session=False)
        rows = [{"user_id": user_id, "notification_key": key} for key in active_keys]
        stmt = (
            pg_insert(NotificationReadModel)
            .values(rows)
            .on_conflict_do_nothing(constraint="uq_notification_read_user_key")
        )
        res = db.execute(stmt)
        db.commit()
        return int(res.rowcount or 0)

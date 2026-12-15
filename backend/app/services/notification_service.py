from datetime import datetime, timedelta, timezone
from typing import Dict, List
from uuid import UUID
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.batch import BatchModel, BatchStage, BatchStatus
from app.models.device import DeviceModel, DeviceStatus
from app.models.notification import NotificationReadModel
from app.models.scan import EggScanModel, RoutingAction
from app.schemas.notification import NotificationFeedResponse, NotificationItem

FARM_TIMEZONE = timezone(timedelta(hours=8))
SEVERITY_RANK: Dict[str, int] = {"error": 0, "warning": 1, "info": 2}
STALE_HEARTBEAT_SECONDS = 90


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class NotificationService:
    """Builds strictly database-derived operational notifications with persistent read state."""

    @staticmethod
    def _build_items(db: Session, now: datetime) -> List[NotificationItem]:
        items: List[NotificationItem] = []

        # 1. Batch incubation milestones (Day 10 candling due/upcoming & Day 28 hatch due)
        active_batches = (
            db.query(BatchModel)
            .filter(BatchModel.status.in_([BatchStatus.INCUBATING, BatchStatus.CANDLING_DUE]))
            .order_by(BatchModel.set_date.asc())
            .all()
        )
        setting_batch_ids = [b.batch_id for b in active_batches if b.current_stage == BatchStage.SETTING]
        scanned_by_batch: Dict[str, int] = {}
        if setting_batch_ids:
            scanned_by_batch = {
                batch_id: int(count or 0)
                for batch_id, count in db.query(
                    EggScanModel.batch_id,
                    func.count(EggScanModel.scan_id),
                )
                .filter(EggScanModel.batch_id.in_(setting_batch_ids))
                .group_by(EggScanModel.batch_id)
                .all()
            }

        for batch in active_batches:
            set_dt = _ensure_utc(batch.set_date)
            elapsed = max(0, (now - set_dt).days)
            if batch.current_stage == BatchStage.SETTING and elapsed >= 10:
                scanned_count = scanned_by_batch.get(batch.batch_id, 0)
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
                items.append(
                    NotificationItem(
                        notification_id=f"milestone:hatch_due:{batch.batch_id}",
                        category="MILESTONE",
                        severity="warning",
                        title=f"Day 28 hatch record due: {batch.batch_code}",
                        message=f"Finalize Day 28 hatch counts for {batch.batch_code} ({batch.incubator_id}).",
                        href=f"/batches?batch={batch.batch_id}",
                        entity_id=batch.batch_id,
                        created_at=set_dt + timedelta(days=28),
                    )
                )

        # 2. Pending manual-review scans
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

        # 3. Edge sorter station faults & stale heartbeats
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
                hb is None or (now - hb).total_seconds() > STALE_HEARTBEAT_SECONDS
            ):
                items.append(
                    NotificationItem(
                        notification_id=f"device:stale:{device.device_id}",
                        category="DEVICE",
                        severity="warning",
                        title=f"Stale heartbeat: {device.device_name}",
                        message=f"No heartbeat received from {device.device_id} in over {STALE_HEARTBEAT_SECONDS}s.",
                        href="/devices",
                        entity_id=device.device_id,
                        created_at=hb or (_ensure_utc(device.created_at) if device.created_at else now),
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

from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import Boolean, Column, String, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from app.core.database import Base


class NotificationReadModel(Base):
    """Tracks per-user read acknowledgements for derived operational notifications."""

    __tablename__ = "notification_reads"

    read_id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        PGUUID(as_uuid=True),
        ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    notification_key = Column(String(128), nullable=False)
    read_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("user_id", "notification_key", name="uq_notification_read_user_key"),
    )


class OperationalAlertModel(Base):
    """Persistent operational notifications emitted by Adapt, Edge, or hatchery administrators."""

    __tablename__ = "operational_alerts"

    alert_id = Column(String(128), primary_key=True)
    category = Column(String(32), nullable=False, default="ADAPT")
    severity = Column(String(16), nullable=False, default="warning")
    title = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    href = Column(String(255), nullable=False, default="/")
    entity_id = Column(String(64), nullable=True)
    source = Column(String(64), nullable=False, default="ADAPT")
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    resolved_at = Column(DateTime(timezone=True), nullable=True)

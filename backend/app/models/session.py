import enum
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, DateTime, Enum, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.core.session_metrics import session_metrics


class CandlingStage(str, enum.Enum):
    DAY_10 = "DAY_10"


class CandlingSessionModel(Base):
    __tablename__ = "candling_sessions"

    session_id = Column(PGUUID(as_uuid=True), primary_key=True)
    batch_id = Column(String(64), ForeignKey("batches.batch_id", ondelete="CASCADE"), nullable=False, index=True)
    device_id = Column(String(64), ForeignKey("devices.device_id", ondelete="RESTRICT"), nullable=False)
    stage = Column(Enum(CandlingStage), nullable=False)
    set_number = Column(Integer, nullable=False, default=1)
    operator_name = Column(String(128), nullable=False)
    operator_id = Column(PGUUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    total_scanned = Column(Integer, nullable=False, default=0)
    fertile_count = Column(Integer, nullable=False, default=0)
    infertile_count = Column(Integer, nullable=False, default=0)
    manual_review_count = Column(Integer, nullable=False, default=0)
    avg_inference_ms = Column(Numeric(6, 2), nullable=False, default=0.00)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    batch = relationship("BatchModel", back_populates="sessions")
    device = relationship("DeviceModel", back_populates="sessions")
    scans = relationship(
        "EggScanModel",
        back_populates="session",
        cascade="all, delete-orphan",
        foreign_keys="[EggScanModel.session_id]",
    )

    __table_args__ = (
        UniqueConstraint("session_id", "batch_id", name="uq_candling_sessions_session_batch"),
        UniqueConstraint("batch_id", "set_number", name="uq_candling_sessions_batch_set"),
    )

    @property
    def duration_seconds(self):
        return session_metrics(self.started_at, self.ended_at, self.total_scanned)["duration_seconds"]

    @property
    def eggs_per_minute(self):
        return session_metrics(self.started_at, self.ended_at, self.total_scanned)["eggs_per_minute"]

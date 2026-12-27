from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Index
from app.core.database import Base


class RevokedTokenModel(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("idx_revoked_tokens_expires", "expires_at"),
    )

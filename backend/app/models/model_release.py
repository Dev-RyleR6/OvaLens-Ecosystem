import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ModelReleaseModel(Base):
    """Stores validated ONNX vision model releases, training metrics, and checksums."""

    __tablename__ = "model_releases"

    release_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_tag = Column(String(64), unique=True, nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    source_format = Column(String(16), nullable=False, default="ONNX")
    sha256 = Column(String(64), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    input_shape = Column(String(64), nullable=False, default="1x3x640x640")
    precision = Column(String(16), nullable=False, default="FP32")
    class_names = Column(JSON, nullable=False)
    metrics = Column(JSON, nullable=False, default=dict)
    notes = Column(Text, nullable=True)
    artifacts_url = Column(String(512), nullable=True)
    notebook_url = Column(String(512), nullable=True)
    uploaded_by = Column(String(128), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

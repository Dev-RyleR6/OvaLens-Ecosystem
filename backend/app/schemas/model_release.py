from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict


class ModelReleaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    release_id: UUID
    version_tag: str
    original_filename: str
    stored_filename: str
    source_format: str
    sha256: str
    file_size_bytes: int
    input_shape: str
    precision: str
    class_names: Dict[str, Any]
    metrics: Dict[str, Any]
    notes: Optional[str] = None
    artifacts_url: Optional[str] = None
    notebook_url: Optional[str] = None
    uploaded_by: Optional[str] = None
    created_at: datetime

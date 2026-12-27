from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, ConfigDict
from app.models.session import CandlingStage


class SessionCreate(BaseModel):
    session_id: UUID
    batch_id: str = Field(..., max_length=64)
    device_id: str = Field(..., max_length=64)
    stage: CandlingStage
    set_number: Optional[int] = Field(None, ge=1)
    operator_name: str = Field(..., max_length=128)
    operator_id: Optional[UUID] = None
    started_at: datetime


class SessionEnd(BaseModel):
    ended_at: datetime
    mark_batch_candled: bool = False


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    batch_id: str
    device_id: str
    stage: CandlingStage
    set_number: int = 1
    operator_name: str
    operator_id: Optional[UUID] = None
    started_at: datetime
    ended_at: Optional[datetime]
    total_scanned: int
    fertile_count: int
    infertile_count: int
    manual_review_count: int = 0
    avg_inference_ms: float
    duration_seconds: Optional[float] = None
    eggs_per_minute: Optional[float] = None
    created_at: datetime

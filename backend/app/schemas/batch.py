import re
from datetime import datetime
from typing import Literal, Optional, List
from uuid import UUID
from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.models.batch import DuckBreed, BatchStage, BatchStatus


class BatchCreate(BaseModel):
    batch_code: str = Field(..., min_length=3, max_length=64)
    breed: str = Field(..., min_length=2, max_length=32)
    incubator_id: str = Field(..., max_length=64)
    initial_egg_count: int = Field(..., gt=0)
    set_date: datetime
    notes: Optional[str] = None

    @field_validator("breed", mode="before")
    @classmethod
    def normalize_breed(cls, value):
        if isinstance(value, DuckBreed):
            return value.value
        if isinstance(value, str):
            cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", value.strip()).strip("_").upper()
            if len(cleaned) < 2 or len(cleaned) > 32:
                raise ValueError("Breed code must contain 2-32 letters, numbers, or underscores.")
            return cleaned
        return value


class EdgeBatchRegister(BatchCreate):
    model_config = ConfigDict(from_attributes=True, extra="forbid")
    batch_id: str = Field(..., min_length=1, max_length=64)
    device_id: str = Field(..., min_length=1, max_length=64)
    operator_name: str = Field(..., min_length=1, max_length=128)
    operator_id: Optional[UUID] = None
    initial_egg_count: int = Field(..., gt=0, le=1000000, strict=True)
    notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("batch_id", "batch_code", "incubator_id", "device_id", "operator_name", mode="before")
    @classmethod
    def nonblank(cls, value):
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            raise ValueError("Must not be blank")
        return value

    @field_validator("set_date")
    @classmethod
    def actual_set_date(cls, value):
        if value.tzinfo is None:
            raise ValueError("Set date must include its timezone")
        from datetime import timezone, timedelta
        farm_zone = timezone(timedelta(hours=8))
        if value.astimezone(farm_zone).date() > datetime.now(farm_zone).date():
            raise ValueError("Incubation set date cannot be in the future")
        return value


class BatchUpdate(BaseModel):
    incubator_id: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[BatchStatus] = None
    hatched_count: Optional[int] = None
    unhatched_count: Optional[int] = None


class AdvanceStagePayload(BaseModel):
    stage: BatchStage


class BatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_id: str
    batch_code: str
    breed: str
    incubator_id: str
    initial_egg_count: int
    set_date: datetime
    target_hatch_date: datetime
    current_stage: BatchStage
    status: BatchStatus
    hatched_count: int
    unhatched_count: int
    notes: Optional[str]
    recheck_requested: bool = False
    recheck_reason: Optional[str] = None
    recheck_requested_by: Optional[str] = None
    recheck_requested_at: Optional[datetime] = None
    created_by: Optional[UUID]
    created_at: datetime
    updated_at: datetime
    total_scanned: Optional[int] = None
    session_count: Optional[int] = None
    max_set_number: Optional[int] = None


class BatchSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_id: str
    batch_code: str
    breed: str
    incubator_id: str
    initial_egg_count: int
    set_date: datetime
    target_hatch_date: datetime
    current_stage: BatchStage
    status: BatchStatus
    hatched_count: int = 0
    unhatched_count: int = 0
    total_scanned: int = 0
    fertile_count: int = 0
    infertile_count: int = 0
    manual_review_count: int = 0
    fertility_rate: float = 0.0
    hatchability_rate: float = 0.0
    total_scan_duration_seconds: Optional[float] = None
    notes: Optional[str] = None
    elapsed_days: int = 0
    milestone_alert: Optional[str] = None
    candling_status: Literal["NOT_CANDLED", "PARTIAL", "COMPLETED"] = "NOT_CANDLED"
    recheck_requested: bool = False
    recheck_reason: Optional[str] = None
    recheck_requested_by: Optional[str] = None
    recheck_requested_at: Optional[datetime] = None


class FinalizeHatchPayload(BaseModel):
    hatched_count: int = Field(..., ge=0)
    unhatched_count: Optional[int] = Field(None, ge=0)
    notes: Optional[str] = None


class SessionSummaryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    stage: str
    set_number: int = 1
    operator_name: str
    operator_id: Optional[UUID] = None
    started_at: datetime
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    eggs_per_minute: Optional[float] = None
    total_scanned: int
    fertile_count: int
    infertile_count: int
    manual_review_count: int = 0
    fertility_rate: float
    avg_inference_ms: float


class BatchAnalyticsResponse(BaseModel):
    batch_id: str
    batch_code: str
    breed: str
    incubator_id: str
    initial_egg_count: int
    set_date: datetime
    target_hatch_date: datetime
    current_stage: BatchStage
    status: BatchStatus
    elapsed_days: int
    
    # Quantitative Breakdown
    total_scanned_day_10: int
    fertile_day_10: int
    infertile_penoy_day_10: int
    manual_review_day_10: int = 0
    day_10_fertility_rate: float
    
    # Financial Salvage
    penoy_salvage_value_php: float
    electricity_saved_php: float
    projected_duckling_revenue_php: float
    
    # Hatching Metrics
    hatched_count: int
    unhatched_count: int
    actual_hatchability_rate: float
    
    # Candling Runs
    total_scan_duration_seconds: Optional[float] = None
    sessions: List[SessionSummaryItem]


class MilestoneCheckResponse(BaseModel):
    evaluated_batches: int
    updated_batches: int
    alerts: List[dict]


class BatchForecastResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    batch_id: str
    batch_code: str
    breed: str
    initial_egg_count: int
    elapsed_days: int
    current_stage: BatchStage
    status: BatchStatus

    # Biological Indicators
    detected_fertility_rate: float
    breed_baseline_fertility: float
    expected_embryo_viability_rate: float

    # Day 28 Predictions
    predicted_hatched_count: int
    predicted_hatchability_rate: float
    predicted_unhatched_count: int

    # Financial Forecast
    penoy_realized_revenue_php: float
    projected_duckling_revenue_php: float
    projected_total_revenue_php: float

    # Anomaly Diagnostics
    anomaly_status: str  # OPTIMAL | WARNING | CRITICAL
    confidence_level: str  # HIGH | MEDIUM | LOW
    advisory_notes: List[str]


class BatchRecheckPayload(BaseModel):
    action: Literal["REQUEST", "RESOLVE"] = "REQUEST"
    reason: Optional[str] = Field(None, max_length=500)


class BatchInventoryResponse(BaseModel):
    batch_id: str
    batch_code: str
    breed: str
    incubator_id: str
    current_stage: BatchStage
    status: BatchStatus
    initial_egg_count: int
    total_scanned: int
    fertile_count: int
    infertile_count: int
    manual_review_count: int
    overridden_count: int
    photos_recorded_count: int
    proof_coverage_pct: float
    unscanned_or_variance: int
    repeat_scan_excess: int
    penoy_salvaged_count: int
    fertile_retained_count: int
    hatched_count: int
    unhatched_count: int
    hatch_unaccounted_variance: int
    session_count: int
    recheck_requested: bool = False
    recheck_reason: Optional[str] = None
    recheck_requested_by: Optional[str] = None
    recheck_requested_at: Optional[datetime] = None

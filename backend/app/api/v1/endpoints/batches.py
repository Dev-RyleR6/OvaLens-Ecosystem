from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.batch import DuckBreed, BatchStatus, BatchModel
from app.models.scan import EggScanModel
from app.models.session import CandlingSessionModel
from app.models.user import UserModel
from app.models.audit import AuditLogModel
from app.schemas.batch import (
    BatchCreate, BatchUpdate, BatchResponse, BatchSummaryResponse, AdvanceStagePayload,
    BatchAnalyticsResponse, BatchInventoryResponse, BatchRecheckPayload, FinalizeHatchPayload,
    MilestoneCheckResponse, BatchForecastResponse, EdgeBatchRegister
)
from app.services.batch_service import BatchService
from app.services.forecast_service import ForecastService
from app.api.deps import get_current_user, require_manager_or_admin, verify_api_key, verify_user_or_api_key

router = APIRouter(prefix="/batches", tags=["Incubation Batches"])


@router.get("", response_model=List[BatchSummaryResponse], summary="List all incubation batches with metrics")
def list_batches(
    status: Optional[BatchStatus] = None,
    breed: Optional[DuckBreed] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    return BatchService.list_batch_summaries(db, status=status, breed=breed, limit=limit, offset=offset)


@router.get("/active", response_model=List[BatchResponse], summary="List active incubation batches for Edge selection")
def list_active_batches(
    include_ids: Optional[List[str]] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    filters = [BatchModel.status.in_([BatchStatus.INCUBATING, BatchStatus.CANDLING_DUE])]
    if include_ids:
        clean_ids = [bid.strip() for bid in include_ids if bid and bid.strip()]
        if clean_ids:
            filters.append(BatchModel.batch_id.in_(clean_ids[:100]))
    batches = db.query(BatchModel).filter(or_(*filters)).all()
    if not batches:
        return []
    batch_id_list = [b.batch_id for b in batches]
    counts = {
        batch_id: int(count or 0)
        for batch_id, count in db.query(
            EggScanModel.batch_id,
            func.count(EggScanModel.scan_id),
        )
        .filter(EggScanModel.batch_id.in_(batch_id_list))
        .group_by(EggScanModel.batch_id)
        .all()
    }
    session_meta = {
        batch_id: (int(cnt or 0), int(max_set or 0))
        for batch_id, cnt, max_set in db.query(
            CandlingSessionModel.batch_id,
            func.count(CandlingSessionModel.session_id),
            func.coalesce(func.max(CandlingSessionModel.set_number), 0),
        )
        .filter(CandlingSessionModel.batch_id.in_(batch_id_list))
        .group_by(CandlingSessionModel.batch_id)
        .all()
    }
    return [
        BatchResponse.model_validate(b).model_copy(update={
            "total_scanned": counts.get(b.batch_id, 0),
            "session_count": session_meta.get(b.batch_id, (0, 0))[0],
            "max_set_number": session_meta.get(b.batch_id, (0, 0))[1],
        })
        for b in batches
    ]


@router.post("/register", response_model=BatchResponse, summary="Register an offline batch from an authenticated Edge station")
def register_edge_batch(payload: EdgeBatchRegister, db: Session = Depends(get_db), api_key=Depends(verify_api_key)):
    return BatchService.register_edge_batch(db, payload)


@router.post("/check-milestones", response_model=MilestoneCheckResponse, summary="Evaluate elapsed incubation days and flag due candling/transfer milestones")
def check_milestones(
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    return BatchService.check_due_milestones(db)


@router.post("", response_model=BatchResponse, summary="Create a new incubation batch")
def create_batch(
    payload: BatchCreate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user)
):
    return BatchService.create_batch(db, payload, user_id=current_user.user_id)


@router.get("/{batch_id}", response_model=BatchResponse, summary="Get batch details by ID")
def get_batch(batch_id: str, db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return BatchService.get_batch(db, batch_id)


@router.get("/{batch_id}/analytics", response_model=BatchAnalyticsResponse, summary="Get deep batch analytics and embryo mortality breakdown")
def get_batch_analytics(batch_id: str, db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return BatchService.get_batch_deep_analytics(db, batch_id)


@router.get("/{batch_id}/forecast", response_model=BatchForecastResponse, summary="Predict Day 28 hatch yield, revenue forecast, and biological anomalies")
def get_batch_forecast(batch_id: str, db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return ForecastService.get_batch_forecast(db, batch_id)


@router.put("/{batch_id}", response_model=BatchResponse, summary="Update batch status or hatch counts")
def update_batch(
    batch_id: str,
    payload: BatchUpdate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    batch = BatchService.update_batch(db, batch_id, payload)
    
    # Audit log
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="BATCH_UPDATED",
        entity_type="BATCH",
        entity_id=batch_id,
        details={"updated_fields": list(payload.model_dump(exclude_unset=True).keys()), "updated_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    return batch


@router.post("/{batch_id}/advance-stage", response_model=BatchResponse, summary="Advance batch incubation milestone stage")
def advance_batch_stage(
    batch_id: str,
    payload: AdvanceStagePayload,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    batch = BatchService.advance_stage(db, batch_id, payload.stage)
    
    # Audit log
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="STAGE_ADVANCED",
        entity_type="BATCH",
        entity_id=batch_id,
        details={"new_stage": payload.stage, "advanced_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    return batch


@router.post("/{batch_id}/finalize-hatch", response_model=BatchResponse, summary="Finalize Day 28 hatch trial and record duckling count")
def finalize_hatch(
    batch_id: str,
    payload: FinalizeHatchPayload,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    batch = BatchService.finalize_hatch(db, batch_id, payload)
    
    # Audit log
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="BATCH_HATCH_FINALIZED",
        entity_type="BATCH",
        entity_id=batch_id,
        details={"hatched_count": payload.hatched_count, "unhatched_count": batch.unhatched_count, "finalized_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    return batch


@router.get("/{batch_id}/summary", response_model=BatchSummaryResponse, summary="Get comprehensive batch metrics summary")
def get_batch_summary(batch_id: str, db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return BatchService.get_batch_summary(db, batch_id)


@router.get("/{batch_id}/inventory", response_model=BatchInventoryResponse, summary="Get egg & Penoy inventory reconciliation and proof metrics")
def get_batch_inventory(batch_id: str, db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    return BatchService.get_batch_inventory(db, batch_id)


@router.post("/{batch_id}/recheck", response_model=BatchResponse, summary="Request or resolve a batch classification retry / double-check")
def recheck_batch(
    batch_id: str,
    payload: BatchRecheckPayload,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    return BatchService.set_batch_recheck(
        db,
        batch_id=batch_id,
        action=payload.action,
        reason=payload.reason,
        actor_email=current_user.email,
        actor_id=current_user.user_id,
    )


@router.delete("/{batch_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete or archive an incubation batch")
def delete_batch(
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    BatchService.delete_batch(db, batch_id)
    
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="BATCH_DELETED",
        entity_type="BATCH",
        entity_id=batch_id,
        details={"deleted_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    return None


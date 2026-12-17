from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError
from app.core.database import get_db
from app.models.session import CandlingSessionModel, CandlingStage
from app.models.batch import BatchModel, BatchStage, BatchStatus
from app.schemas.session import SessionCreate, SessionEnd, SessionResponse
from app.api.deps import verify_api_key, get_current_user, verify_user_or_api_key
from app.core.exceptions import OvaLensAPIException
from app.models.audit import AuditLogModel
from app.models.user import UserModel
from app.services.batch_service import BatchService
from app.services.scan_service import allocate_batch_set_number

router = APIRouter(prefix="/sessions", tags=["Candling Sessions"])


@router.get("", response_model=List[SessionResponse], summary="List candling sessions")
def list_sessions(
    batch_id: Optional[str] = None,
    stage: Optional[CandlingStage] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    query = db.query(CandlingSessionModel)
    if batch_id:
        query = query.filter(CandlingSessionModel.batch_id == batch_id)
    if stage:
        query = query.filter(CandlingSessionModel.stage == stage)
    return query.order_by(desc(CandlingSessionModel.started_at)).offset(offset).limit(limit).all()


@router.post("", response_model=SessionResponse, summary="Start a new candling session from Edge machine")
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    # Verify batch exists
    batch = db.query(BatchModel).filter(BatchModel.batch_id == payload.batch_id).first()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Batch '{payload.batch_id}' not found.")

    existing = db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == payload.session_id).first()
    if existing:
        if existing.batch_id != payload.batch_id:
            raise OvaLensAPIException(
                "Session ID is already registered to a different batch.",
                status_code=409,
                error_code="SESSION_BATCH_MISMATCH",
            )
        return existing

    if payload.operator_id is not None and db.get(UserModel, payload.operator_id) is None:
        raise OvaLensAPIException("Registered operator was not found.", 422, "INVALID_OPERATOR")

    assigned_set = allocate_batch_set_number(db, payload.batch_id, payload.set_number)
    session = CandlingSessionModel(
        session_id=payload.session_id,
        batch_id=payload.batch_id,
        device_id=payload.device_id,
        stage=payload.stage,
        set_number=assigned_set,
        operator_name=payload.operator_name,
        operator_id=payload.operator_id,
        started_at=payload.started_at
    )
    # Day 10 candling completion is confirmed explicitly via PUT /sessions/{id}/end
    # (mark_batch_candled=True) or manually by a manager so partial runs stay incomplete.
    db.add(session)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == payload.session_id).first()
        if existing:
            if existing.batch_id != payload.batch_id:
                raise OvaLensAPIException(
                    "Session ID is already registered to a different batch.",
                    status_code=409,
                    error_code="SESSION_BATCH_MISMATCH",
                )
            return existing
        session = CandlingSessionModel(
            session_id=payload.session_id,
            batch_id=payload.batch_id,
            device_id=payload.device_id,
            stage=payload.stage,
            set_number=allocate_batch_set_number(db, payload.batch_id, None),
            operator_name=payload.operator_name,
            operator_id=payload.operator_id,
            started_at=payload.started_at,
        )
        db.add(session)
        db.commit()
    db.refresh(session)
    return session


@router.get("/{session_id}", response_model=SessionResponse, summary="Get session metrics by ID")
def get_session(
    session_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    session = db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Session '{session_id}' not found.")
    return session


@router.put("/{session_id}/end", response_model=SessionResponse, summary="Mark session as ended")
def end_session(
    session_id: UUID,
    payload: SessionEnd,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    session = db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Session '{session_id}' not found.")

    if (payload.ended_at.utcoffset() is None or session.started_at.utcoffset() is None
            or payload.ended_at < session.started_at):
        raise OvaLensAPIException("Session end must be timezone-aware and at or after its start.",
                                  status_code=422, error_code="INVALID_SESSION_END")
    session.ended_at = payload.ended_at
    if payload.mark_batch_candled and session.stage == CandlingStage.DAY_10:
        batch = db.query(BatchModel).filter(BatchModel.batch_id == session.batch_id).first()
        if batch and batch.status not in (BatchStatus.COMPLETED, BatchStatus.ARCHIVED):
            _, hatch_alert = BatchService._compute_milestone(batch.set_date, BatchStage.DAY_10)
            target_status = BatchStatus.CANDLING_DUE if hatch_alert else BatchStatus.INCUBATING
            if batch.current_stage == BatchStage.SETTING:
                batch.current_stage = BatchStage.DAY_10
                batch.status = target_status
                db.add(
                    AuditLogModel(
                        user_id=session.operator_id,
                        action="BATCH_CANDLING_CONFIRMED",
                        entity_type="Batch",
                        entity_id=batch.batch_id,
                        details={
                            "batch_code": batch.batch_code,
                            "session_id": str(session.session_id),
                            "operator_name": session.operator_name,
                            "source": "edge",
                        },
                    )
                )
            elif batch.current_stage == BatchStage.DAY_10 and batch.status == BatchStatus.CANDLING_DUE and not hatch_alert:
                batch.status = BatchStatus.INCUBATING
    db.commit()
    db.refresh(session)
    return session

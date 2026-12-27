from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_manager_admin_or_api_key, verify_user_or_api_key
from app.core.database import get_db
from app.models.user import UserModel
from app.schemas.notification import (
    AdaptNotificationCreate,
    AdaptNotificationResponse,
    NotificationFeedResponse,
    NotificationMarkReadResponse,
    NotificationReadRequest,
)
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationFeedResponse, summary="List operational alerts for the current user")
def list_notifications(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    """Return derived batch milestone, defect, accountability, device, and Adapt alerts with per-user read state."""
    return NotificationService.get_feed(db, current_user.user_id)


@router.get("/adapt", response_model=NotificationFeedResponse, summary="Notification feed endpoint for Adapt and Edge integrations")
def get_adapt_notifications(
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    """Return active operational alerts for Adapt/Edge clients authenticated by X-API-Key or Bearer JWT."""
    return NotificationService.get_adapt_feed(db, user_id=current_user.user_id if current_user else None)


@router.post("/adapt", response_model=AdaptNotificationResponse, status_code=status.HTTP_201_CREATED, summary="Emit an operational or Adapt alert")
def create_adapt_notification(
    payload: AdaptNotificationCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_manager_admin_or_api_key),
):
    """Create or update a persistent Adapt notification visible across dashboard and Adapt feeds."""
    return NotificationService.upsert_adapt_alert(db, payload)


@router.post("/adapt/{alert_id}/resolve", response_model=AdaptNotificationResponse, summary="Resolve an active Adapt notification")
def resolve_adapt_notification(
    alert_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_manager_admin_or_api_key),
):
    """Mark a persistent Adapt notification as resolved."""
    resolved = NotificationService.resolve_adapt_alert(db, alert_id)
    if not resolved:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Alert '{alert_id}' not found.")
    return resolved


@router.post("/read", response_model=NotificationMarkReadResponse, summary="Mark one notification as read")
def mark_notification_read(
    payload: NotificationReadRequest,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    """Record a persistent read acknowledgement for one notification key."""
    marked = NotificationService.mark_read(db, current_user.user_id, payload.notification_id)
    return NotificationMarkReadResponse(marked_count=marked)


@router.post("/read-all", response_model=NotificationMarkReadResponse, summary="Mark all current notifications as read")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    """Record persistent read acknowledgements for all active operational notifications."""
    marked = NotificationService.mark_all_read(db, current_user.user_id)
    return NotificationMarkReadResponse(marked_count=marked)

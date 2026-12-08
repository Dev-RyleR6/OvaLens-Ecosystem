from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import UserModel
from app.schemas.notification import (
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
    """Return derived batch milestone, manual-review, and device alerts with per-user read state."""
    return NotificationService.get_feed(db, current_user.user_id)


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

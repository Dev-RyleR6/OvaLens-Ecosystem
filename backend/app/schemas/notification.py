from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


NotificationCategory = Literal["MILESTONE", "REVIEW", "DEVICE"]
NotificationSeverity = Literal["info", "warning", "error"]


class NotificationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: str
    category: NotificationCategory
    severity: NotificationSeverity
    title: str
    message: str
    href: str
    entity_id: Optional[str] = None
    created_at: datetime
    is_read: bool = False


class NotificationFeedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: List[NotificationItem]
    unread_count: int
    total_count: int
    generated_at: datetime


class NotificationReadRequest(BaseModel):
    notification_id: str = Field(..., min_length=1, max_length=128)


class NotificationMarkReadResponse(BaseModel):
    marked_count: int

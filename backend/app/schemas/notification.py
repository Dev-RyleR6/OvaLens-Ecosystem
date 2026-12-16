from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


NotificationCategory = Literal["MILESTONE", "REVIEW", "DEVICE", "DEFECT", "ACCOUNTABILITY", "ADAPT"]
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


class AdaptNotificationCreate(BaseModel):
    alert_id: Optional[str] = Field(None, min_length=1, max_length=128)
    category: NotificationCategory = "ADAPT"
    severity: NotificationSeverity = "warning"
    title: str = Field(..., min_length=1, max_length=160)
    message: str = Field(..., min_length=1, max_length=1000)
    href: str = Field("/", max_length=255)
    entity_id: Optional[str] = Field(None, max_length=64)
    source: str = Field("ADAPT", max_length=64)


class AdaptNotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: str
    category: str
    severity: str
    title: str
    message: str
    href: str
    entity_id: Optional[str] = None
    source: str
    is_active: bool
    created_at: datetime
    resolved_at: Optional[datetime] = None

import re
from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator, ConfigDict
from app.models.user import UserRole

EMAIL_REGEX = r"^[\w\.-]+@[\w\.-]+\.\w+$"


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not re.match(EMAIL_REGEX, cleaned):
        raise ValueError("Invalid email address format.")
    return cleaned


class UserLogin(BaseModel):
    email: str = Field(..., description="User email address")
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _normalize_email(v)


class UserCreate(BaseModel):
    email: str = Field(..., description="User email address")
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=2, max_length=128)
    role: UserRole = UserRole.OPERATOR

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _normalize_email(v)


class UserAdminUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=128)
    email: Optional[str] = Field(None, description="Updated user email address")
    role: Optional[UserRole] = None
    password: Optional[str] = Field(None, min_length=6, description="Optional replacement password (min 6 characters)")

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2 or len(cleaned) > 128:
            raise ValueError("Full name must be between 2 and 128 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _normalize_email(v)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    must_change_password: bool = False
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TokenPayload(BaseModel):
    sub: Optional[str] = None
    role: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, description="New password must be at least 6 characters.")


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=128)


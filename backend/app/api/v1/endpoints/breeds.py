import re
from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.deps import require_manager_or_admin, verify_user_or_api_key
from app.models.breed import BreedModel
from app.models.user import UserModel

router = APIRouter(prefix="/breeds", tags=["Breeds"])

DEFAULT_BREEDS = (
    ("KAYUMANGGI", "IP-Kayumanggi"),
    ("ITIM", "IP-Itim"),
    ("KHAKI", "IP-Khaki"),
)


class BreedCreate(BaseModel):
    breed_code: str = Field(..., min_length=2, max_length=32, description="Short uppercase identifier (e.g. MUSCOVY)")
    display_name: str = Field(..., min_length=2, max_length=64, description="Display label (e.g. Muscovy Duck)")

    @field_validator("breed_code")
    @classmethod
    def normalize_code(cls, v: str) -> str:
        code = re.sub(r"[^A-Za-z0-9_]+", "_", v.strip()).strip("_").upper()
        if len(code) < 2 or len(code) > 32:
            raise ValueError("Breed code must contain 2–32 letters, numbers, or underscores.")
        return code

    @field_validator("display_name")
    @classmethod
    def normalize_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2 or len(cleaned) > 64:
            raise ValueError("Display name must be between 2 and 64 characters.")
        return cleaned


class BreedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    breed_code: str
    display_name: str
    is_active: bool
    created_at: datetime


@router.get("", response_model=List[BreedResponse], summary="List all registered duck breeds")
def list_breeds(
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    rows = db.query(BreedModel).filter(BreedModel.is_active == True).order_by(BreedModel.created_at.asc(), BreedModel.breed_code.asc()).all()
    if not rows:
        for code, name in DEFAULT_BREEDS:
            if not db.get(BreedModel, code):
                db.add(BreedModel(breed_code=code, display_name=name, is_active=True))
        db.commit()
        rows = db.query(BreedModel).filter(BreedModel.is_active == True).order_by(BreedModel.created_at.asc(), BreedModel.breed_code.asc()).all()
    return rows


@router.post("", response_model=BreedResponse, status_code=status.HTTP_201_CREATED, summary="Register a new duck breed")
def create_breed(
    payload: BreedCreate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    existing = db.get(BreedModel, payload.breed_code)
    if existing:
        if not existing.is_active:
            existing.is_active = True
            existing.display_name = payload.display_name
            db.commit()
            db.refresh(existing)
            return existing
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Breed '{payload.breed_code}' already exists.",
        )

    breed = BreedModel(
        breed_code=payload.breed_code,
        display_name=payload.display_name,
        is_active=True,
    )
    db.add(breed)
    db.commit()
    db.refresh(breed)
    return breed


@router.delete("/{breed_code}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a custom duck breed")
def delete_breed(
    breed_code: str,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    from app.models.batch import BatchModel

    code = breed_code.strip().upper()
    default_codes = {c for c, _ in DEFAULT_BREEDS}
    if code in default_codes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Default Itik Pinas breeds cannot be deleted.",
        )

    breed = db.get(BreedModel, code)
    if not breed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Breed '{code}' not found.",
        )

    batch_count = db.query(BatchModel).filter(BatchModel.breed == code).count()
    if batch_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete '{breed.display_name}' because it is used by {batch_count} batch(es).",
        )

    db.delete(breed)
    db.commit()

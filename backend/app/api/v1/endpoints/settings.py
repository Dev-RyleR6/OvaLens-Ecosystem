from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.settings import HatcherySettingsModel
from app.models.audit import AuditLogModel
from app.models.user import UserModel
from app.schemas.settings import HatcherySettingsResponse, HatcherySettingsUpdate
from app.api.deps import get_current_user, require_admin, require_manager_or_admin, verify_user_or_api_key

router = APIRouter()


def _get_or_create_settings(db: Session) -> HatcherySettingsModel:
    settings = (
        db.query(HatcherySettingsModel)
        .order_by(HatcherySettingsModel.updated_at.desc(), HatcherySettingsModel.setting_id.asc())
        .first()
    )
    if not settings:
        db.execute(
            insert(HatcherySettingsModel)
            .values(singleton_key=1)
            .on_conflict_do_nothing(index_elements=["singleton_key"])
        )
        db.commit()
        settings = (
            db.query(HatcherySettingsModel)
            .order_by(HatcherySettingsModel.updated_at.desc(), HatcherySettingsModel.setting_id.asc())
            .first()
        )
    return settings


@router.get("", response_model=HatcherySettingsResponse, summary="Get facility configuration and economic parameters")
def get_settings(db: Session = Depends(get_db), current_user=Depends(verify_user_or_api_key)):
    """Fetch current institutional settings, candling thresholds, and economic price rates."""
    return _get_or_create_settings(db)


@router.put("", response_model=HatcherySettingsResponse, summary="Update facility configuration")
def update_settings(
    payload: HatcherySettingsUpdate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    """Update facility branding, vision confidence thresholds, and economic prices."""
    settings = _get_or_create_settings(db)
    
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(settings, field, value)
    
    settings.updated_at = datetime.now(timezone.utc)
    
    # Audit log
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="SETTINGS_UPDATED",
        entity_type="HATCHERY_SETTINGS",
        entity_id=str(settings.setting_id),
        details={"updated_fields": list(update_data.keys()), "updated_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    db.refresh(settings)
    
    return settings


@router.post("/backups/create", summary="Trigger automated database snapshot")
def create_backup(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin)
):
    from app.services.backup_service import BackupService
    result = BackupService.create_database_snapshot(db, triggered_by=current_user.email)
    
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="DATABASE_BACKUP_CREATED",
        entity_type="BACKUP",
        entity_id=result["filename"],
        details={"filename": result["filename"], "file_size_kb": result["file_size_kb"], "triggered_by": current_user.email}
    )
    db.add(audit)
    db.commit()
    return result


@router.get("/backups", summary="List database snapshot archives")
def list_backups(current_user: UserModel = Depends(require_manager_or_admin)):
    from app.services.backup_service import BackupService
    return BackupService.list_backups()


@router.get("/backups/{filename}/download", summary="Download database snapshot archive")
def download_backup(
    filename: str,
    current_user: UserModel = Depends(require_manager_or_admin)
):
    import os
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    # Sanitize filename
    clean_name = os.path.basename(filename)
    backup_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../../backups"))
    filepath = os.path.join(backup_dir, clean_name)

    if not os.path.exists(filepath) or not clean_name.endswith(".json.gz"):
        raise HTTPException(status_code=404, detail=f"Backup archive '{clean_name}' not found.")

    return FileResponse(
        path=filepath,
        filename=clean_name,
        media_type="application/gzip"
    )


@router.post("/backups/{filename}/restore", summary="Restore missing records from a database snapshot archive")
def restore_backup(
    filename: str,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_admin),
):
    import os
    from fastapi import HTTPException
    from app.services.backup_service import BackupService

    clean_name = os.path.basename(filename)
    backup_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../../backups"))
    filepath = os.path.join(backup_dir, clean_name)

    if not os.path.exists(filepath) or not clean_name.endswith(".json.gz"):
        raise HTTPException(status_code=404, detail=f"Backup archive '{clean_name}' not found.")

    result = BackupService.restore_database_snapshot(db, filepath)
    audit = AuditLogModel(
        user_id=current_user.user_id,
        action="DATABASE_BACKUP_RESTORED",
        entity_type="BACKUP",
        entity_id=clean_name,
        details={"filename": clean_name, "restored_counts": result["restored_counts"], "restored_by": current_user.email, "severity": "WARNING"},
    )
    db.add(audit)
    db.commit()
    return result


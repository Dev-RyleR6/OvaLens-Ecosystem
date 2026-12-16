import os
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin, require_manager_or_admin, verify_user_or_api_key
from app.core.database import get_db
from app.models.user import UserModel
from app.schemas.device import DeviceResponse
from app.schemas.model_release import ModelReleaseResponse
from app.services.model_service import ModelService, get_model_releases_dir

router = APIRouter(prefix="/models", tags=["Vision Models"])


@router.get("", response_model=List[ModelReleaseResponse], summary="List uploaded vision model releases and metrics")
def list_model_releases(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
):
    return ModelService.list_releases(db)


@router.post(
    "/upload",
    response_model=ModelReleaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a validated ONNX model or PyTorch .pt weights with metrics",
)
async def upload_model_release(
    request: Request,
    file: UploadFile = File(...),
    version_tag: str = Form(..., min_length=1, max_length=64),
    notes: Optional[str] = Form(None),
    map50: Optional[float] = Form(None),
    map50_95: Optional[float] = Form(None),
    precision: Optional[float] = Form(None),
    recall: Optional[float] = Form(None),
    f1: Optional[float] = Form(None),
    epochs: Optional[int] = Form(None),
    dataset_summary: Optional[str] = Form(None),
    artifacts_url: Optional[str] = Form(None),
    notebook_url: Optional[str] = Form(None),
    results_csv: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    client_ip = request.client.host if request.client else None
    return await ModelService.ingest_upload(
        db=db,
        file=file,
        version_tag=version_tag,
        actor_email=current_user.email,
        actor_id=current_user.user_id,
        notes=notes,
        map50=map50,
        map50_95=map50_95,
        precision=precision,
        recall=recall,
        f1=f1,
        epochs=epochs,
        dataset_summary=dataset_summary,
        artifacts_url=artifacts_url,
        notebook_url=notebook_url,
        results_csv=results_csv,
        client_ip=client_ip,
    )


@router.get(
    "/{release_id}/download",
    summary="Download the ONNX binary for a validated model release",
)
def download_model_release(
    release_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(verify_user_or_api_key),
):
    release = ModelService.get_release(db, release_id)
    filepath = os.path.join(get_model_releases_dir(), release.stored_filename)
    if not os.path.isfile(filepath):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored model binary is missing on server.")
    return FileResponse(
        path=filepath,
        media_type="application/octet-stream",
        filename=f"{release.version_tag}.onnx",
        headers={"X-Model-SHA256": release.sha256},
    )


@router.post(
    "/{release_id}/push/{device_id}",
    response_model=DeviceResponse,
    summary="Push a validated model release to an edge station for operator approval",
)
def push_model_to_device(
    release_id: UUID,
    device_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    client_ip = request.client.host if request.client else None
    return ModelService.push_to_device(
        db=db,
        release_id=release_id,
        device_id=device_id,
        actor_email=current_user.email,
        actor_id=current_user.user_id,
        client_ip=client_ip,
    )


@router.patch(
    "/{release_id}",
    response_model=ModelReleaseResponse,
    summary="Update model release metadata, metrics, results CSV, or provenance links",
)
async def update_model_release(
    release_id: UUID,
    request: Request,
    version_tag: Optional[str] = Form(None, max_length=64),
    notes: Optional[str] = Form(None),
    map50: Optional[str] = Form(None),
    map50_95: Optional[str] = Form(None),
    precision: Optional[str] = Form(None),
    recall: Optional[str] = Form(None),
    f1: Optional[str] = Form(None),
    epochs: Optional[str] = Form(None),
    dataset_summary: Optional[str] = Form(None),
    artifacts_url: Optional[str] = Form(None),
    notebook_url: Optional[str] = Form(None),
    results_csv: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_manager_or_admin),
):
    client_ip = request.client.host if request.client else None
    form_data = await request.form()

    def _form_or_clear(field_name: str, parsed_value: Optional[str]) -> Optional[str]:
        if parsed_value is not None:
            return parsed_value
        return "" if field_name in form_data else None

    return await ModelService.update_release(
        db=db,
        release_id=release_id,
        actor_email=current_user.email,
        actor_id=current_user.user_id,
        version_tag=version_tag,
        notes=_form_or_clear("notes", notes),
        map50=_form_or_clear("map50", map50),
        map50_95=_form_or_clear("map50_95", map50_95),
        precision=_form_or_clear("precision", precision),
        recall=_form_or_clear("recall", recall),
        f1=_form_or_clear("f1", f1),
        epochs=_form_or_clear("epochs", epochs),
        dataset_summary=_form_or_clear("dataset_summary", dataset_summary),
        artifacts_url=_form_or_clear("artifacts_url", artifacts_url),
        notebook_url=_form_or_clear("notebook_url", notebook_url),
        results_csv=results_csv,
        client_ip=client_ip,
    )


@router.delete(
    "/{release_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unused model release",
)
def delete_model_release(
    release_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_admin),
):
    client_ip = request.client.host if request.client else None
    ModelService.delete_release(
        db=db,
        release_id=release_id,
        actor_email=current_user.email,
        actor_id=current_user.user_id,
        client_ip=client_ip,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

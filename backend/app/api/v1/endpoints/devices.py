from datetime import datetime, timezone
from typing import List, Optional, Any, Dict
from fastapi import APIRouter, Depends, HTTPException, Request, status, Response
from sqlalchemy.orm import Session
import requests

from app.core.config import settings
from app.core.database import get_db
from app.models.audit import AuditLogModel
from app.models.device import DeviceModel, DeviceStatus
from app.models.session import CandlingSessionModel
from app.schemas.device import (
    DeviceRegister,
    DeviceHeartbeat,
    DeviceResponse,
    DeviceCalibrationUpdate,
    CalibrationDecisionPayload,
    ModelDecisionPayload,
    validate_edge_url,
)
from app.services.model_service import ModelService
from app.api.deps import verify_api_key, get_current_user, require_admin, require_manager_or_admin

router = APIRouter(prefix="/devices", tags=["Edge Devices"])


@router.get("", response_model=List[DeviceResponse], summary="List all registered edge sorting stations")
def list_devices(db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    return db.query(DeviceModel).all()


@router.get("/{device_id}", response_model=DeviceResponse, summary="Get details for a single edge sorting station")
def get_device(
    device_id: str,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")
    return device


@router.get("/{device_id}/live", summary="Fetch real-time diagnostics directly from the edge app")
def get_device_live(
    device_id: str,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")

    raw_edge_url = device.edge_url or (f"http://{device.ip_address}:8008" if device.ip_address else "http://localhost:8008")
    try:
        edge_url = validate_edge_url(raw_edge_url)
    except ValueError:
        edge_url = None
    # Release any read transaction snapshot before probing Edge over HTTP.
    db.rollback()
    
    # Actively probe the Edge App's real HTTP server (no redirects to guard against SSRF)
    try:
        if not edge_url:
            raise ValueError("Invalid Edge URL")
        resp = requests.get(
            f"{edge_url}/api/device",
            headers={"X-API-Key": settings.API_KEY},
            timeout=2.0,
            allow_redirects=False,
        )
        if resp.status_code == 200:
            payload = resp.json()
            live_data = payload.get("device", payload)
            
            device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
            if not device:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")

            # Update database record with fresh live state
            device.telemetry = live_data
            if live_data.get("status"):
                try:
                    device.status = DeviceStatus(live_data["status"])
                except Exception:
                    device.status = DeviceStatus.ONLINE
            else:
                device.status = DeviceStatus.ONLINE

            if live_data.get("ip_address"):
                device.ip_address = live_data["ip_address"]
            if live_data.get("hardware_platform"):
                device.hardware_platform = live_data["hardware_platform"]
            if live_data.get("ai_model", {}).get("model_version"):
                device.model_version = live_data["ai_model"]["model_version"]
            device.edge_url = edge_url
            device.last_heartbeat = datetime.now(timezone.utc)
            db.commit()
            db.refresh(device)

            return {
                "device_id": device_id,
                "is_live": True,
                "edge_url": edge_url,
                "device": device,
                "telemetry": live_data
            }
    except HTTPException:
        raise
    except Exception:
        pass

    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).first()
    return {
        "device_id": device_id,
        "is_live": False,
        "edge_url": edge_url,
        "device": device,
        "telemetry": (device.telemetry or {}) if device else {}
    }


@router.get("/{device_id}/preview", summary="Proxy real-time camera snapshot from edge app")
def get_device_camera_preview(
    device_id: str,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")

    raw_edge_url = device.edge_url or (f"http://{device.ip_address}:8008" if device.ip_address else "http://localhost:8008")
    try:
        edge_url = validate_edge_url(raw_edge_url)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Edge station URL.")
    try:
        if not edge_url:
            raise ValueError("Invalid Edge URL")
        resp = requests.get(
            f"{edge_url}/camera/snapshot",
            headers={"X-API-Key": settings.API_KEY},
            timeout=2.5,
            allow_redirects=False,
        )
        if resp.status_code == 200:
            return Response(content=resp.content, media_type="image/jpeg")
    except Exception:
        pass
    raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Edge camera frame unavailable.")


@router.post("/register", response_model=DeviceResponse, summary="Register or update an edge machine")
def register_device(
    payload: DeviceRegister,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == payload.device_id).first()
    if not device:
        device = DeviceModel(
            device_id=payload.device_id,
            device_name=payload.device_name,
            hardware_platform=payload.hardware_platform,
            model_version=payload.model_version,
            ip_address=payload.ip_address,
            edge_url=payload.edge_url,
            telemetry=payload.telemetry,
            conveyor_speed_cm_s=payload.conveyor_speed_cm_s,
            conveyor_dist_cm=payload.conveyor_dist_cm,
            servo_pulse_ms=payload.servo_pulse_ms,
            last_heartbeat=datetime.now(timezone.utc)
        )
        db.add(device)
    else:
        if payload.device_name and (not device.device_name or device.device_name == device.device_id):
            device.device_name = payload.device_name
        device.hardware_platform = payload.hardware_platform
        device.model_version = payload.model_version
        if payload.ip_address:
            device.ip_address = payload.ip_address
        if payload.edge_url:
            device.edge_url = payload.edge_url
        if payload.telemetry:
            device.telemetry = payload.telemetry
        device.conveyor_speed_cm_s = payload.conveyor_speed_cm_s
        device.conveyor_dist_cm = payload.conveyor_dist_cm
        device.servo_pulse_ms = payload.servo_pulse_ms
        device.last_heartbeat = datetime.now(timezone.utc)

    db.commit()
    db.refresh(device)
    return device


@router.post("/{device_id}/model-decision", response_model=DeviceResponse, summary="Record Edge operator accept/decline decision for staged model update")
def record_model_decision(
    device_id: str,
    payload: ModelDecisionPayload,
    request: Request,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    client_ip = request.client.host if request.client else None
    return ModelService.record_device_decision(db=db, device_id=device_id, payload=payload, client_ip=client_ip)


@router.patch("/{device_id}", response_model=DeviceResponse, summary="Save device name or calibration record")
def update_device_calibration(
    device_id: str,
    payload: DeviceCalibrationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user = Depends(require_manager_or_admin),
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")
    client_ip = request.client.host if request.client else None
    renamed = False
    if payload.device_name is not None and payload.device_name != device.device_name:
        old_name = device.device_name
        device.device_name = payload.device_name
        renamed = True
        db.add(AuditLogModel(
            user_id=current_user.user_id,
            action="DEVICE_UPDATED",
            entity_type="DEVICE",
            entity_id=device_id,
            details={"old_name": old_name, "new_name": payload.device_name, "updated_by": current_user.email},
            ip_address=client_ip,
        ))

    if payload.conveyor_speed_cm_s is not None:
        device.conveyor_speed_cm_s = payload.conveyor_speed_cm_s
    if payload.conveyor_dist_cm is not None:
        device.conveyor_dist_cm = payload.conveyor_dist_cm
    if payload.servo_pulse_ms is not None:
        device.servo_pulse_ms = payload.servo_pulse_ms

    has_calibration_fields = any(
        val is not None
        for val in (
            payload.conveyor_speed_cm_s,
            payload.conveyor_dist_cm,
            payload.servo_pulse_ms,
            payload.edge_calibration,
        )
    )
    if not renamed and payload.device_name is None and not has_calibration_fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide a device name or at least one calibration parameter to update.",
        )

    if payload.stage_for_edge and has_calibration_fields:
        existing_sync = dict(device.calibration_sync or {})
        next_revision = int(existing_sync.get("revision") or 0) + 1
        requested: Dict[str, Any] = {}
        if payload.conveyor_speed_cm_s is not None:
            requested["conveyor_speed_cm_s"] = float(payload.conveyor_speed_cm_s)
        if payload.conveyor_dist_cm is not None:
            requested["conveyor_dist_cm"] = float(payload.conveyor_dist_cm)
        if payload.servo_pulse_ms is not None:
            requested["servo_pulse_ms"] = int(payload.servo_pulse_ms)
        if payload.edge_calibration is not None:
            requested.update(payload.edge_calibration.model_dump(exclude_none=True))

        device.calibration_sync = {
            "revision": next_revision,
            "status": "PENDING",
            "requested": requested,
            "requested_by": current_user.email,
            "requested_at": datetime.now(timezone.utc).isoformat(),
            "responded_by": None,
            "responded_at": None,
            "response_reason": None,
            "applied_calibration": None,
        }
        db.add(AuditLogModel(
            user_id=current_user.user_id,
            action="DEVICE_CALIBRATION_STAGED",
            entity_type="DEVICE",
            entity_id=device_id,
            details={"revision": next_revision, "requested": requested, "severity": "WARNING"},
            ip_address=client_ip,
        ))

    db.commit()
    db.refresh(device)
    # Staging updates the backend record; physical execution still requires local Edge approval.
    return device


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete an unused edge sorter device")
def delete_device(
    device_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user = Depends(require_admin),
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")
    has_sessions = (
        db.query(CandlingSessionModel.session_id)
        .filter(CandlingSessionModel.device_id == device_id)
        .first()
        is not None
    )
    if has_sessions:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete device '{device_id}' because recorded candling sessions reference it.",
        )
    client_ip = request.client.host if request.client else None
    db.delete(device)
    db.add(AuditLogModel(
        user_id=current_user.user_id,
        action="DEVICE_DELETED",
        entity_type="DEVICE",
        entity_id=device_id,
        details={"device_name": device.device_name, "deleted_by": current_user.email, "severity": "WARNING"},
        ip_address=client_ip,
    ))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{device_id}/calibration-decision", response_model=DeviceResponse, summary="Record Edge operator accept/decline decision for staged calibration")
def record_calibration_decision(
    device_id: str,
    payload: CalibrationDecisionPayload,
    request: Request,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")

    current_sync = dict(device.calibration_sync or {})
    if not current_sync or "revision" not in current_sync:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending calibration update exists for this station.")

    if int(current_sync["revision"]) != payload.revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Staged calibration revision mismatch (current {current_sync['revision']}, received {payload.revision}).",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    responded_by = (payload.operator_name or "").strip() or "Edge operator"
    reason = (payload.reason or "").strip() or None

    current_sync["status"] = payload.decision
    current_sync["responded_by"] = responded_by
    current_sync["responded_at"] = now_iso
    current_sync["response_reason"] = reason
    current_sync["applied_calibration"] = payload.applied_calibration if payload.decision == "ACCEPTED" else None
    device.calibration_sync = current_sync

    if payload.decision == "ACCEPTED" and isinstance(payload.applied_calibration, dict):
        applied = payload.applied_calibration
        if isinstance(applied.get("conveyor_speed_cm_s"), (int, float)) and applied["conveyor_speed_cm_s"] > 0:
            device.conveyor_speed_cm_s = applied["conveyor_speed_cm_s"]
        if isinstance(applied.get("conveyor_dist_cm"), (int, float)) and applied["conveyor_dist_cm"] > 0:
            device.conveyor_dist_cm = applied["conveyor_dist_cm"]
        if isinstance(applied.get("servo_pulse_ms"), int) and applied["servo_pulse_ms"] > 0:
            device.servo_pulse_ms = applied["servo_pulse_ms"]

    client_ip = request.client.host if request.client else None
    db.add(AuditLogModel(
        action=f"DEVICE_CALIBRATION_{payload.decision}",
        entity_type="DEVICE",
        entity_id=device_id,
        details={
            "revision": payload.revision,
            "decision": payload.decision,
            "operator": responded_by,
            "reason": reason,
            "severity": "INFO" if payload.decision == "ACCEPTED" else "WARNING",
        },
        ip_address=client_ip,
    ))

    db.commit()
    db.refresh(device)
    return device


@router.post("/{device_id}/heartbeat", response_model=DeviceResponse, summary="Edge machine heartbeat ping")
def device_heartbeat(
    device_id: str,
    payload: DeviceHeartbeat,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not registered.")

    device.status = payload.status
    if payload.ip_address:
        device.ip_address = payload.ip_address
    if payload.edge_url:
        device.edge_url = payload.edge_url
    if payload.hardware_platform:
        device.hardware_platform = payload.hardware_platform
    if payload.model_version:
        device.model_version = payload.model_version
    if payload.telemetry:
        device.telemetry = payload.telemetry
    device.last_heartbeat = datetime.now(timezone.utc)

    db.commit()
    db.refresh(device)
    return device


@router.post("/{device_id}/model-decision", response_model=DeviceResponse, summary="Record Edge operator accept/decline decision for staged model update")
def record_model_decision(
    device_id: str,
    payload: ModelDecisionPayload,
    request: Request,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key),
):
    client_ip = request.client.host if request.client else None
    return ModelService.record_device_decision(db=db, device_id=device_id, payload=payload, client_ip=client_ip)

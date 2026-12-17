import ipaddress
import re
from datetime import datetime
from typing import Optional, Dict, Any, Literal
from urllib.parse import urlparse
from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.models.device import DeviceStatus


def validate_edge_url(value: Optional[str]) -> Optional[str]:
    """Allow only http(s) URLs targeting non-metadata hosts without credentials or query strings."""
    if value is None:
        return None
    cleaned = value.strip().rstrip("/")
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise ValueError("Edge URL must be 255 characters or fewer.")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("Edge URL must use http:// or https:// with a valid hostname.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Edge URL must not include credentials, query strings, or fragments.")
    host = parsed.hostname.strip().lower()
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_link_local or addr.is_multicast or addr.is_unspecified:
            raise ValueError("Edge URL cannot target link-local, multicast, or unspecified addresses.")
    except ValueError as exc:
        if "cannot target" in str(exc):
            raise
        # Hostname: allow valid DNS/local hostnames, reject obvious metadata aliases
        if host in {"metadata.google.internal", "metadata"} or not re.fullmatch(r"[a-z0-9.-]+", host):
            raise ValueError("Edge URL hostname is invalid or restricted.")
    return cleaned


class DeviceRegister(BaseModel):
    device_id: str = Field(..., max_length=64)
    device_name: str = Field(..., max_length=128)
    hardware_platform: str = "Raspberry Pi 5"
    model_version: str = "yolov8n-onnx-v1.0"
    ip_address: Optional[str] = None
    edge_url: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None
    conveyor_speed_cm_s: float = 10.00
    conveyor_dist_cm: float = 25.00
    servo_pulse_ms: int = 250

    @field_validator("edge_url")
    @classmethod
    def check_edge_url(cls, value: Optional[str]) -> Optional[str]:
        return validate_edge_url(value)


class DeviceHeartbeat(BaseModel):
    ip_address: Optional[str] = None
    status: DeviceStatus = DeviceStatus.ONLINE
    edge_url: Optional[str] = None
    hardware_platform: Optional[str] = None
    model_version: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None

    @field_validator("edge_url")
    @classmethod
    def check_edge_url(cls, value: Optional[str]) -> Optional[str]:
        return validate_edge_url(value)


class EdgeCalibrationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holder_steps: Optional[int] = Field(None, ge=10, le=100000)
    sorter_steps: Optional[int] = Field(None, ge=1, le=1000000)
    gate_clearance_steps: Optional[int] = Field(None, ge=1, le=50000)
    speed_us: Optional[int] = Field(None, ge=200, le=5000)
    settle_ms: Optional[int] = Field(None, ge=0, le=10000)
    hold_ms: Optional[int] = Field(None, ge=0, le=10000)
    passage_ms: Optional[int] = Field(None, ge=0, le=10000)
    neutral_angle: Optional[int] = Field(None, ge=0, le=180)
    fertile_angle: Optional[int] = Field(None, ge=0, le=180)
    infertile_angle: Optional[int] = Field(None, ge=0, le=180)
    reject_lead_ms: Optional[int] = Field(None, ge=-500, le=1500)
    reject_sweep_ms: Optional[int] = Field(None, ge=80, le=1000)
    sort_confidence: Optional[float] = Field(None, ge=0.70, le=0.99, allow_inf_nan=False)


class DeviceCalibrationUpdate(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    device_name: Optional[str] = Field(None, min_length=1, max_length=128)
    conveyor_speed_cm_s: Optional[float] = Field(None, gt=0, le=100, allow_inf_nan=False)
    conveyor_dist_cm: Optional[float] = Field(None, gt=0, le=999, allow_inf_nan=False)
    servo_pulse_ms: Optional[int] = Field(None, ge=1, le=60000)
    edge_calibration: Optional[EdgeCalibrationPatch] = None
    stage_for_edge: bool = True

    @field_validator("device_name", mode="before")
    @classmethod
    def strip_device_name(cls, value):
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Device name cannot be blank.")
        return cleaned


class CalibrationDecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(..., ge=1)
    decision: Literal["ACCEPTED", "DECLINED"]
    operator_name: Optional[str] = Field(None, max_length=128)
    reason: Optional[str] = Field(None, max_length=255)
    applied_calibration: Optional[Dict[str, Any]] = None


class ModelDecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(..., ge=1)
    decision: Literal["ACCEPTED", "DECLINED"]
    operator_name: Optional[str] = Field(None, max_length=128)
    reason: Optional[str] = Field(None, max_length=255)
    applied_model_version: Optional[str] = Field(None, max_length=64)


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    device_name: str
    ip_address: Optional[str]
    hardware_platform: str
    model_version: str
    status: DeviceStatus
    last_heartbeat: Optional[datetime]
    conveyor_speed_cm_s: float
    conveyor_dist_cm: float
    servo_pulse_ms: int
    edge_url: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None
    calibration_sync: Optional[Dict[str, Any]] = None
    model_sync: Optional[Dict[str, Any]] = None
    created_at: datetime

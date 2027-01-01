import os
import gzip
import json
from datetime import datetime, timezone
from typing import List, Dict, Any
from uuid import UUID
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.user import UserModel, UserRole
from app.models.device import DeviceModel, DeviceStatus
from app.models.batch import BatchModel, DuckBreed, BatchStage, BatchStatus
from app.models.breed import BreedModel
from app.models.session import CandlingSessionModel, CandlingStage
from app.models.scan import EggScanModel, FertilityClass, RoutingAction
from app.models.settings import HatcherySettingsModel
from app.models.audit import AuditLogModel
from app.models.notification import NotificationReadModel

BACKUP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "backups")
MAX_BACKUP_DECOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB decompressed safety limit


def _iso(dt):
    return dt.isoformat() if dt is not None else None


def _parse_dt(val):
    if val is None:
        return None
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


class BackupService:
    """
    Automated Hatchery Database Backup & Restore Engine.
    Creates complete compressed snapshots across all PostgreSQL tables and supports transactional restore.
    """

    @staticmethod
    def create_database_snapshot(db: Session, triggered_by: str = "System Automated") -> Dict[str, Any]:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"ovalens_backup_{timestamp}.json.gz"
        filepath = os.path.join(BACKUP_DIR, filename)

        users = [
            {
                "user_id": str(u.user_id),
                "email": u.email,
                "hashed_password": u.hashed_password,
                "full_name": u.full_name,
                "role": u.role.value,
                "is_active": u.is_active,
                "created_at": _iso(u.created_at),
                "updated_at": _iso(u.updated_at),
            }
            for u in db.query(UserModel).all()
        ]
        devices = [
            {
                "device_id": d.device_id,
                "device_name": d.device_name,
                "ip_address": d.ip_address,
                "hardware_platform": d.hardware_platform,
                "model_version": d.model_version,
                "status": d.status.value,
                "last_heartbeat": _iso(d.last_heartbeat),
                "conveyor_speed_cm_s": float(d.conveyor_speed_cm_s),
                "conveyor_dist_cm": float(d.conveyor_dist_cm),
                "servo_pulse_ms": d.servo_pulse_ms,
                "edge_url": d.edge_url,
                "telemetry": d.telemetry,
                "calibration_sync": d.calibration_sync,
                "model_sync": d.model_sync,
                "created_at": _iso(d.created_at),
            }
            for d in db.query(DeviceModel).all()
        ]
        breeds = [
            {
                "breed_code": br.breed_code,
                "display_name": br.display_name,
                "is_active": bool(br.is_active),
                "created_at": _iso(br.created_at),
            }
            for br in db.query(BreedModel).all()
        ]
        batches = [
            {
                "batch_id": b.batch_id,
                "batch_code": b.batch_code,
                "breed": b.breed.value if hasattr(b.breed, "value") else str(b.breed),
                "incubator_id": b.incubator_id,
                "initial_egg_count": b.initial_egg_count,
                "set_date": _iso(b.set_date),
                "target_hatch_date": _iso(b.target_hatch_date),
                "current_stage": b.current_stage.value,
                "status": b.status.value,
                "hatched_count": b.hatched_count,
                "unhatched_count": b.unhatched_count,
                "notes": b.notes,
                "created_by": str(b.created_by) if b.created_by else None,
                "created_at": _iso(b.created_at),
                "updated_at": _iso(b.updated_at),
            }
            for b in db.query(BatchModel).all()
        ]
        sessions = [
            {
                "session_id": str(s.session_id),
                "batch_id": s.batch_id,
                "device_id": s.device_id,
                "stage": s.stage.value,
                "operator_name": s.operator_name,
                "operator_id": str(s.operator_id) if s.operator_id else None,
                "started_at": _iso(s.started_at),
                "ended_at": _iso(s.ended_at),
                "total_scanned": s.total_scanned,
                "fertile_count": s.fertile_count,
                "infertile_count": s.infertile_count,
                "manual_review_count": s.manual_review_count,
                "avg_inference_ms": float(s.avg_inference_ms),
                "created_at": _iso(s.created_at),
            }
            for s in db.query(CandlingSessionModel).all()
        ]
        scans = [
            {
                "scan_id": str(sc.scan_id),
                "session_id": str(sc.session_id),
                "batch_id": sc.batch_id,
                "sequence_number": sc.sequence_number,
                "final_class": sc.final_class.value,
                "confidence": float(sc.confidence),
                "inference_ms": sc.inference_ms,
                "routing_action": sc.routing_action.value,
                "image_url": sc.image_url,
                "thumbnail_url": sc.thumbnail_url,
                "detections": sc.detections or [],
                "cradle_index": sc.cradle_index,
                "aspect_ratio": float(sc.aspect_ratio) if sc.aspect_ratio is not None else None,
                "vascular_index": float(sc.vascular_index) if sc.vascular_index is not None else None,
                "is_overridden": bool(sc.is_overridden),
                "override_reason": sc.override_reason,
                "overridden_at": _iso(sc.overridden_at),
                "scanned_at": _iso(sc.scanned_at),
                "synced_at": _iso(sc.synced_at),
            }
            for sc in db.query(EggScanModel).yield_per(500)
        ]
        settings_record = db.query(HatcherySettingsModel).first()
        settings_data = (
            {
                "setting_id": str(settings_record.setting_id),
                "singleton_key": settings_record.singleton_key,
                "facility_name": settings_record.facility_name,
                "institution": settings_record.institution,
                "penoy_unit_price_php": float(settings_record.penoy_unit_price_php),
                "duckling_unit_price_php": float(settings_record.duckling_unit_price_php),
                "electricity_kwh_rate_php": float(settings_record.electricity_kwh_rate_php),
                "kwh_saved_per_culled_egg": float(settings_record.kwh_saved_per_culled_egg),
                "confidence_threshold": float(settings_record.confidence_threshold),
                "conveyor_speed_cm_s": float(settings_record.conveyor_speed_cm_s),
                "conveyor_distance_cm": float(settings_record.conveyor_distance_cm),
                "device_offline_timeout_seconds": int(getattr(settings_record, "device_offline_timeout_seconds", 90)),
                "low_fertility_alert_threshold": float(getattr(settings_record, "low_fertility_alert_threshold", 60.0)),
                "high_review_rate_alert_threshold": float(getattr(settings_record, "high_review_rate_alert_threshold", 20.0)),
                "overdue_grace_days": int(getattr(settings_record, "overdue_grace_days", 1)),
                "updated_at": _iso(settings_record.updated_at),
            }
            if settings_record
            else {
                "facility_name": "Foundation University Automated Hatchery",
                "institution": "Foundation University - Dumaguete City",
                "penoy_unit_price_php": 14.0,
                "duckling_unit_price_php": 40.0,
                "electricity_kwh_rate_php": 12.5,
                "kwh_saved_per_culled_egg": 0.2,
                "confidence_threshold": 0.85,
                "conveyor_speed_cm_s": 10.0,
                "conveyor_distance_cm": 25.0,
                "device_offline_timeout_seconds": 90,
                "low_fertility_alert_threshold": 60.0,
                "high_review_rate_alert_threshold": 20.0,
                "overdue_grace_days": 1,
            }
        )
        audit_logs = [
            {
                "log_id": a.log_id,
                "user_id": str(a.user_id) if a.user_id else None,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "details": a.details or {},
                "ip_address": a.ip_address,
                "created_at": _iso(a.created_at),
            }
            for a in db.query(AuditLogModel).order_by(AuditLogModel.log_id.asc()).yield_per(500)
        ]
        notification_reads = [
            {
                "read_id": str(nr.read_id),
                "user_id": str(nr.user_id),
                "notification_key": nr.notification_key,
                "read_at": _iso(nr.read_at),
            }
            for nr in db.query(NotificationReadModel).all()
        ]

        backup_payload = {
            "version": "2.1.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "triggered_by": triggered_by,
            "records_count": {
                "users": len(users),
                "devices": len(devices),
                "breeds": len(breeds),
                "batches": len(batches),
                "sessions": len(sessions),
                "scans": len(scans),
                "audit_logs": len(audit_logs),
                "notification_reads": len(notification_reads),
            },
            "data": {
                "settings": settings_data,
                "users": users,
                "devices": devices,
                "breeds": breeds,
                "batches": batches,
                "sessions": sessions,
                "scans": scans,
                "audit_logs": audit_logs,
                "notification_reads": notification_reads,
            }
        }

        with gzip.open(filepath, "wt", encoding="utf-8") as gz_file:
            json.dump(backup_payload, gz_file, separators=(",", ":"), default=str)

        file_size_bytes = os.path.getsize(filepath)

        return {
            "status": "success",
            "filename": filename,
            "filepath": filepath,
            "file_size_kb": round(file_size_bytes / 1024, 2),
            "created_at": backup_payload["created_at"],
            "records_summary": backup_payload["records_count"],
        }

    @staticmethod
    def restore_database_snapshot(db: Session, filepath: str) -> Dict[str, Any]:
        """Restore missing records from a gzipped JSON backup inside a single database transaction."""
        with gzip.open(filepath, "rb") as gz_file:
            raw_bytes = gz_file.read(MAX_BACKUP_DECOMPRESSED_BYTES + 1)
        if len(raw_bytes) > MAX_BACKUP_DECOMPRESSED_BYTES:
            raise ValueError("Backup archive exceeds maximum decompressed size limit.")
        payload = json.loads(raw_bytes.decode("utf-8"))

        data = payload.get("data")
        if not isinstance(data, dict):
            raise ValueError("Invalid backup archive format: missing 'data' object.")

        restored: Dict[str, int] = {}

        # 1. Settings
        cfg = data.get("settings")
        if isinstance(cfg, dict):
            stmt = insert(HatcherySettingsModel).values(
                singleton_key=1,
                facility_name=cfg.get("facility_name", "Foundation University Automated Hatchery"),
                institution=cfg.get("institution", "Foundation University - Dumaguete City"),
                penoy_unit_price_php=cfg.get("penoy_unit_price_php", 14.0),
                duckling_unit_price_php=cfg.get("duckling_unit_price_php", 40.0),
                electricity_kwh_rate_php=cfg.get("electricity_kwh_rate_php", 12.5),
                kwh_saved_per_culled_egg=cfg.get("kwh_saved_per_culled_egg", 0.2),
                confidence_threshold=cfg.get("confidence_threshold", 0.85),
                conveyor_speed_cm_s=cfg.get("conveyor_speed_cm_s", 10.0),
                conveyor_distance_cm=cfg.get("conveyor_distance_cm", 25.0),
                device_offline_timeout_seconds=int(cfg.get("device_offline_timeout_seconds", 90)),
                low_fertility_alert_threshold=float(cfg.get("low_fertility_alert_threshold", 60.0)),
                high_review_rate_alert_threshold=float(cfg.get("high_review_rate_alert_threshold", 20.0)),
                overdue_grace_days=int(cfg.get("overdue_grace_days", 1)),
                updated_at=_parse_dt(cfg.get("updated_at")) or datetime.now(timezone.utc),
            ).on_conflict_do_nothing(index_elements=["singleton_key"])
            restored["settings"] = int(db.execute(stmt).rowcount or 0)

        # 2. Users (skip rows lacking password hashes from legacy pre-2.1.0 archives)
        user_rows = [
            {
                "user_id": UUID(u["user_id"]),
                "email": u["email"],
                "hashed_password": u["hashed_password"],
                "full_name": u["full_name"],
                "role": UserRole(u["role"]),
                "is_active": bool(u.get("is_active", True)),
                "created_at": _parse_dt(u.get("created_at")) or datetime.now(timezone.utc),
                "updated_at": _parse_dt(u.get("updated_at")) or datetime.now(timezone.utc),
            }
            for u in data.get("users", [])
            if u.get("hashed_password")
        ]
        restored["users"] = (
            len(db.execute(insert(UserModel).values(user_rows).on_conflict_do_nothing().returning(UserModel.user_id)).scalars().all())
            if user_rows
            else 0
        )

        # 3. Devices
        device_rows = [
            {
                "device_id": d["device_id"],
                "device_name": d["device_name"],
                "ip_address": d.get("ip_address"),
                "hardware_platform": d.get("hardware_platform", "Raspberry Pi 5"),
                "model_version": d.get("model_version", "yolov8n-onnx-v1.0"),
                "status": DeviceStatus(d.get("status", "OFFLINE")),
                "last_heartbeat": _parse_dt(d.get("last_heartbeat")),
                "conveyor_speed_cm_s": d.get("conveyor_speed_cm_s", 10.0),
                "conveyor_dist_cm": d.get("conveyor_dist_cm", 25.0),
                "servo_pulse_ms": int(d.get("servo_pulse_ms", 250)),
                "edge_url": d.get("edge_url"),
                "telemetry": d.get("telemetry"),
                "calibration_sync": d.get("calibration_sync"),
                "model_sync": d.get("model_sync"),
                "created_at": _parse_dt(d.get("created_at")) or datetime.now(timezone.utc),
            }
            for d in data.get("devices", [])
        ]
        restored["devices"] = (
            len(db.execute(insert(DeviceModel).values(device_rows).on_conflict_do_nothing().returning(DeviceModel.device_id)).scalars().all())
            if device_rows
            else 0
        )

        # 3b. Breeds (restored before batches to preserve custom display names)
        breed_rows = [
            {
                "breed_code": str(br["breed_code"]).strip().upper(),
                "display_name": br["display_name"],
                "is_active": bool(br.get("is_active", True)),
                "created_at": _parse_dt(br.get("created_at")) or datetime.now(timezone.utc),
            }
            for br in data.get("breeds", [])
            if br.get("breed_code") and br.get("display_name")
        ]
        restored["breeds"] = (
            len(db.execute(insert(BreedModel).values(breed_rows).on_conflict_do_nothing().returning(BreedModel.breed_code)).scalars().all())
            if breed_rows
            else 0
        )

        # 4. Batches
        batch_rows = [
            {
                "batch_id": b["batch_id"],
                "batch_code": b["batch_code"],
                "breed": str(b["breed"]).strip().upper(),
                "incubator_id": b["incubator_id"],
                "initial_egg_count": int(b["initial_egg_count"]),
                "set_date": _parse_dt(b["set_date"]),
                "target_hatch_date": _parse_dt(b.get("target_hatch_date")) or _parse_dt(b["set_date"]),
                "current_stage": BatchStage(b["current_stage"]),
                "status": BatchStatus(b["status"]),
                "hatched_count": int(b.get("hatched_count", 0)),
                "unhatched_count": int(b.get("unhatched_count", 0)),
                "notes": b.get("notes"),
                "recheck_requested": bool(b.get("recheck_requested", False)),
                "recheck_reason": b.get("recheck_reason"),
                "recheck_requested_by": b.get("recheck_requested_by"),
                "recheck_requested_at": _parse_dt(b.get("recheck_requested_at")),
                "created_by": UUID(b["created_by"]) if b.get("created_by") else None,
                "created_at": _parse_dt(b.get("created_at")) or datetime.now(timezone.utc),
                "updated_at": _parse_dt(b.get("updated_at")) or datetime.now(timezone.utc),
            }
            for b in data.get("batches", [])
        ]
        restored["batches"] = (
            len(db.execute(insert(BatchModel).values(batch_rows).on_conflict_do_nothing().returning(BatchModel.batch_id)).scalars().all())
            if batch_rows
            else 0
        )

        # 5. Candling Sessions (skip legacy snapshots without device_id)
        session_rows = [
            {
                "session_id": UUID(s["session_id"]),
                "batch_id": s["batch_id"],
                "device_id": s["device_id"],
                "stage": CandlingStage(s["stage"]),
                "operator_name": s["operator_name"],
                "operator_id": UUID(s["operator_id"]) if s.get("operator_id") else None,
                "started_at": _parse_dt(s["started_at"]),
                "ended_at": _parse_dt(s.get("ended_at")),
                "total_scanned": int(s.get("total_scanned", 0)),
                "fertile_count": int(s.get("fertile_count", 0)),
                "infertile_count": int(s.get("infertile_count", 0)),
                "manual_review_count": int(s.get("manual_review_count", 0)),
                "avg_inference_ms": s.get("avg_inference_ms", 0.0),
                "created_at": _parse_dt(s.get("created_at")) or datetime.now(timezone.utc),
            }
            for s in data.get("sessions", [])
            if s.get("device_id")
        ]
        restored["sessions"] = (
            len(db.execute(insert(CandlingSessionModel).values(session_rows).on_conflict_do_nothing().returning(CandlingSessionModel.session_id)).scalars().all())
            if session_rows
            else 0
        )

        # 6. Egg Scans (chunked insert)
        scans_restored = 0
        scans_list = data.get("scans", [])
        for start in range(0, len(scans_list), 500):
            chunk = [
                {
                    "scan_id": UUID(sc["scan_id"]),
                    "session_id": UUID(sc["session_id"]),
                    "batch_id": sc["batch_id"],
                    "sequence_number": int(sc["sequence_number"]),
                    "final_class": FertilityClass(sc["final_class"]),
                    "confidence": float(sc["confidence"]),
                    "inference_ms": int(sc.get("inference_ms", 0)),
                    "routing_action": RoutingAction(sc["routing_action"]),
                    "image_url": sc.get("image_url"),
                    "thumbnail_url": sc.get("thumbnail_url"),
                    "detections": sc.get("detections") or [],
                    "cradle_index": sc.get("cradle_index"),
                    "aspect_ratio": sc.get("aspect_ratio"),
                    "vascular_index": sc.get("vascular_index"),
                    "is_overridden": bool(sc.get("is_overridden", False)),
                    "override_reason": sc.get("override_reason"),
                    "overridden_at": _parse_dt(sc.get("overridden_at")),
                    "scanned_at": _parse_dt(sc["scanned_at"]),
                    "synced_at": _parse_dt(sc.get("synced_at")) or datetime.now(timezone.utc),
                }
                for sc in scans_list[start:start + 500]
            ]
            if chunk:
                scans_restored += len(
                    db.execute(insert(EggScanModel).values(chunk).on_conflict_do_nothing(index_elements=["scan_id"]).returning(EggScanModel.scan_id)).scalars().all()
                )
        restored["scans"] = scans_restored

        # 7. Notification Reads & Audit Logs
        read_rows = [
            {
                "read_id": UUID(nr["read_id"]),
                "user_id": UUID(nr["user_id"]),
                "notification_key": nr["notification_key"],
                "read_at": _parse_dt(nr["read_at"]),
            }
            for nr in data.get("notification_reads", [])
        ]
        restored["notification_reads"] = (
            len(db.execute(insert(NotificationReadModel).values(read_rows).on_conflict_do_nothing().returning(NotificationReadModel.read_id)).scalars().all())
            if read_rows
            else 0
        )

        audit_rows = [
            {
                "log_id": int(a["log_id"]),
                "user_id": UUID(a["user_id"]) if a.get("user_id") else None,
                "action": a["action"],
                "entity_type": a["entity_type"],
                "entity_id": a["entity_id"],
                "details": a.get("details") or {},
                "ip_address": a.get("ip_address"),
                "created_at": _parse_dt(a.get("created_at")) or datetime.now(timezone.utc),
            }
            for a in data.get("audit_logs", [])
        ]
        restored["audit_logs"] = (
            len(db.execute(insert(AuditLogModel).values(audit_rows).on_conflict_do_nothing(index_elements=["log_id"]).returning(AuditLogModel.log_id)).scalars().all())
            if audit_rows
            else 0
        )
        if audit_rows:
            db.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('audit_logs', 'log_id'), "
                    "COALESCE((SELECT MAX(log_id) FROM audit_logs), 1), true);"
                )
            )

        db.commit()
        return {"status": "restored", "version": payload.get("version"), "restored_counts": restored}

    @staticmethod
    def list_backups() -> List[Dict[str, Any]]:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        files = [f for f in os.listdir(BACKUP_DIR) if f.endswith(".json.gz")]
        files.sort(reverse=True)

        results = []
        for filename in files:
            filepath = os.path.join(BACKUP_DIR, filename)
            size_kb = round(os.path.getsize(filepath) / 1024, 2)
            results.append({
                "filename": filename,
                "file_size_kb": size_kb,
                "created_at": datetime.fromtimestamp(os.path.getctime(filepath), timezone.utc).isoformat()
            })
        return results

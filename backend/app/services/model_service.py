import ast
import csv
import hashlib
import io
import math
import os
import re
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit import AuditLogModel
from app.models.device import DeviceModel
from app.models.model_release import ModelReleaseModel
from app.schemas.device import ModelDecisionPayload

try:
    import numpy as np
    import onnxruntime as ort

    _HAVE_ORT = True
except Exception:
    np = None  # type: ignore
    ort = None  # type: ignore
    _HAVE_ORT = False

try:
    from ultralytics import YOLO

    _HAVE_YOLO = True
except Exception:
    YOLO = None  # type: ignore
    _HAVE_YOLO = False


MAX_MODEL_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB safety ceiling
MAX_RESULTS_CSV_BYTES = 5 * 1024 * 1024  # 5 MB ceiling for training CSV logs
VERSION_TAG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ALLOWED_EXTENSIONS = {".onnx", ".pt"}
CLASS_MAP = {
    "0": "FERTILE",
    "fertile": "FERTILE",
    "viable": "FERTILE",
    "egg_fertile": "FERTILE",
    "1": "INFERTILE",
    "infertile": "INFERTILE",
    "penoy": "INFERTILE",
    "non_fertile": "INFERTILE",
    "egg_infertile": "INFERTILE",
}


def get_model_releases_dir() -> str:
    storage_root = os.path.dirname(os.path.abspath(settings.STORAGE_DIR.rstrip("/\\")))
    target = os.path.join(storage_root, "model_releases")
    os.makedirs(target, exist_ok=True)
    return target


def _normalize_pct(value: Optional[float], label: str) -> Optional[float]:
    if value is None:
        return None
    if not math.isfinite(value) or value < 0 or value > 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{label} must be between 0 and 100 (or 0.0 to 1.0).",
        )
    scaled = value * 100.0 if value <= 1.0 else value
    return round(scaled, 2)


def _parse_optional_pct_form(raw: Optional[str], label: str) -> tuple[bool, Optional[float]]:
    if raw is None:
        return False, None
    cleaned = raw.strip()
    if not cleaned:
        return True, None
    try:
        parsed = float(cleaned)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{label} must be a valid number.",
        )
    return True, _normalize_pct(parsed, label)


def _parse_optional_epochs_form(raw: Optional[str]) -> tuple[bool, Optional[int]]:
    if raw is None:
        return False, None
    cleaned = raw.strip()
    if not cleaned:
        return True, None
    try:
        parsed = int(float(cleaned))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Epochs must be a whole number between 1 and 5000.",
        )
    if parsed < 1 or parsed > 5000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Epochs must be between 1 and 5000.",
        )
    return True, parsed


def _validate_version_tag(raw: str) -> str:
    clean_tag = raw.strip()
    if not clean_tag or not VERSION_TAG_PATTERN.fullmatch(clean_tag) or ".." in clean_tag:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Version tag must start with a letter or digit and contain only letters, digits, '.', '_' or '-'.",
        )
    return clean_tag


def _validate_optional_url(raw: Optional[str], label: str) -> Optional[str]:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) > 512:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{label} must be 512 characters or fewer.",
        )
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{label} must be a valid http:// or https:// URL.",
        )
    return cleaned


def _parse_results_csv(raw_bytes: bytes) -> Dict[str, Any]:
    """Extract summary metrics and per-epoch training curves from Ultralytics results.csv."""
    try:
        text = raw_bytes.decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = [
            {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None}
            for row in reader
        ]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not parse results CSV: {exc}",
        )
    if not rows:
        return {}

    def _pick_float(row: Dict[str, str], candidates: tuple[str, ...]) -> Optional[float]:
        for key in candidates:
            if key in row and row[key] != "":
                try:
                    val = float(row[key])
                    if math.isfinite(val):
                        return val
                except ValueError:
                    continue
        return None

    metric_columns = {
        "map50": ("metrics/mAP50(B)", "metrics/mAP50", "mAP50"),
        "map50_95": ("metrics/mAP50-95(B)", "metrics/mAP50-95", "mAP50-95"),
        "precision": ("metrics/precision(B)", "metrics/precision", "precision"),
        "recall": ("metrics/recall(B)", "metrics/recall", "recall"),
    }
    loss_columns = {
        "train_box_loss": ("train/box_loss", "box_loss"),
        "val_box_loss": ("val/box_loss",),
        "train_cls_loss": ("train/cls_loss", "cls_loss"),
        "val_cls_loss": ("val/cls_loss",),
    }

    best_idx = 0
    best_score = -1.0
    history: List[Dict[str, Any]] = []
    for idx, row in enumerate(rows):
        score = _pick_float(row, metric_columns["map50_95"])
        if score is not None and score > best_score:
            best_score = score
            best_idx = idx

        epoch_raw = _pick_float(row, ("epoch", "Epoch"))
        point: Dict[str, Any] = {
            "epoch": int(round(epoch_raw)) if epoch_raw is not None else idx + 1,
        }
        has_metric = False
        for metric_key, cols in metric_columns.items():
            val = _pick_float(row, cols)
            if val is not None and 0.0 <= val <= 100.0:
                point[metric_key] = round(val * 100.0 if val <= 1.0 else val, 2)
                has_metric = True
        for loss_key, cols in loss_columns.items():
            val = _pick_float(row, cols)
            if val is not None and val >= 0.0:
                point[loss_key] = round(val, 4)
                has_metric = True
        if has_metric:
            history.append(point)

    best_row = rows[best_idx] if best_score >= 0 else rows[-1]

    out: Dict[str, Any] = {}
    epoch_val = _pick_float(rows[-1], ("epoch", "Epoch"))
    if epoch_val is not None:
        out["epochs"] = int(round(epoch_val))

    for metric_key, cols in metric_columns.items():
        val = _pick_float(best_row, cols)
        if val is not None:
            out[metric_key] = _normalize_pct(val, metric_key)

    if history:
        if len(history) > 120:
            step = len(history) / 120.0
            keep_indices = {0, len(history) - 1, min(best_idx, len(history) - 1)}
            for i in range(120):
                keep_indices.add(min(len(history) - 1, int(round(i * step))))
            history = [history[i] for i in sorted(keep_indices)]
        out["training_history"] = history

    return out


def _validate_and_profile_onnx(onnx_path: str) -> Dict[str, Any]:
    """Verify two-class static YOLOv8 ONNX contract and measure benchmark latency."""
    if not _HAVE_ORT or ort is None or np is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ONNX Runtime is not available on the server to validate uploaded models.",
        )

    try:
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = ort.InferenceSession(onnx_path, sess_options=opts, providers=["CPUExecutionProvider"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid ONNX model file: {exc}",
        )

    inputs = session.get_inputs()
    outputs = session.get_outputs()
    if (
        len(inputs) != 1
        or len(inputs[0].shape) != 4
        or inputs[0].shape[0] != 1
        or inputs[0].shape[1] != 3
        or not isinstance(inputs[0].shape[2], int)
        or inputs[0].shape[2] != inputs[0].shape[3]
        or inputs[0].type not in {"tensor(float)", "tensor(float16)"}
        or len(outputs) != 1
        or len(outputs[0].shape) != 3
        or outputs[0].shape[:2] != [1, 6]
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Model must be a static two-class YOLOv8 detector (input [1,3,N,N] FP16/FP32 and output [1,6,M]). "
                f"Got input={getattr(inputs[0], 'shape', None)} output={getattr(outputs[0], 'shape', None)}."
            ),
        )

    metadata = session.get_modelmeta().custom_metadata_map or {}
    try:
        names = ast.literal_eval(metadata.get("names", "{}"))
    except Exception:
        names = {}
    if isinstance(names, list):
        names = dict(enumerate(names))
    if (
        not isinstance(names, dict)
        or set(names) != {0, 1}
        or CLASS_MAP.get(str(names[0]).lower()) != "FERTILE"
        or CLASS_MAP.get(str(names[1]).lower()) != "INFERTILE"
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"ONNX class metadata must strictly map 0=Fertile and 1=Infertile (got {names}).",
        )

    dtype = np.float16 if inputs[0].type == "tensor(float16)" else np.float32
    precision = "FP16" if inputs[0].type == "tensor(float16)" else "FP32"
    shape_list = [int(dim) for dim in inputs[0].shape]
    dummy = np.zeros(tuple(shape_list), dtype=dtype)
    session.run(None, {inputs[0].name: dummy})  # Warmup pass
    t0 = time.perf_counter()
    session.run(None, {inputs[0].name: dummy})
    benchmark_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    with open(onnx_path, "rb") as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()

    return {
        "sha256": sha256,
        "file_size_bytes": os.path.getsize(onnx_path),
        "input_shape": "x".join(str(x) for x in shape_list),
        "precision": precision,
        "class_names": {"0": str(names[0]), "1": str(names[1])},
        "benchmark_ms": benchmark_ms,
    }


def _export_pt_to_onnx(pt_path: str) -> str:
    if not _HAVE_YOLO or YOLO is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="PyTorch (.pt) conversion requires ultralytics on the server. Upload a pre-exported .onnx file instead.",
        )
    try:
        yolo = YOLO(pt_path)
        names = yolo.names
        if isinstance(names, list):
            names = dict(enumerate(names))
        if (
            not isinstance(names, dict)
            or set(names) != {0, 1}
            or CLASS_MAP.get(str(names[0]).lower()) != "FERTILE"
            or CLASS_MAP.get(str(names[1]).lower()) != "INFERTILE"
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"PyTorch model classes must strictly map 0=Fertile and 1=Infertile (got {names}).",
            )
        # Try FP16 first when GPU is available; cleanly fall back to FP32 CPU export.
        try:
            exported = yolo.export(format="onnx", imgsz=640, half=False, dynamic=False, simplify=True)
        except Exception:
            exported = yolo.export(format="onnx", imgsz=640, half=False, dynamic=False, simplify=False)
        if not exported or not os.path.isfile(str(exported)):
            raise RuntimeError("YOLO exporter did not produce an ONNX file.")
        return str(exported)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to convert .pt weights to ONNX: {exc}",
        )


class ModelService:
    @staticmethod
    def list_releases(db: Session) -> List[ModelReleaseModel]:
        return db.query(ModelReleaseModel).order_by(ModelReleaseModel.created_at.desc()).all()

    @staticmethod
    def get_release(db: Session, release_id: uuid.UUID) -> ModelReleaseModel:
        release = db.query(ModelReleaseModel).filter(ModelReleaseModel.release_id == release_id).first()
        if not release:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model release not found.")
        return release

    @staticmethod
    async def ingest_upload(
        db: Session,
        file: UploadFile,
        version_tag: str,
        actor_email: str,
        actor_id: Optional[uuid.UUID],
        notes: Optional[str] = None,
        map50: Optional[float] = None,
        map50_95: Optional[float] = None,
        precision: Optional[float] = None,
        recall: Optional[float] = None,
        f1: Optional[float] = None,
        epochs: Optional[int] = None,
        dataset_summary: Optional[str] = None,
        artifacts_url: Optional[str] = None,
        notebook_url: Optional[str] = None,
        results_csv: Optional[UploadFile] = None,
        client_ip: Optional[str] = None,
    ) -> ModelReleaseModel:
        clean_tag = _validate_version_tag(version_tag)
        clean_artifacts_url = _validate_optional_url(artifacts_url, "Google Drive / artifacts link")
        clean_notebook_url = _validate_optional_url(notebook_url, "Training notebook link")
        if db.query(ModelReleaseModel).filter(ModelReleaseModel.version_tag == clean_tag).first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A model release with version tag '{clean_tag}' already exists.",
            )

        orig_name = os.path.basename(file.filename or "model.onnx")
        ext = os.path.splitext(orig_name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unsupported file type. Upload a .onnx model or .pt YOLOv8 checkpoint.",
            )

        raw = await file.read()
        if not raw:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Uploaded model file is empty.")
        if len(raw) > MAX_MODEL_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Model file exceeds the 100 MB limit.",
            )

        csv_metrics: Dict[str, Any] = {}
        if results_csv and results_csv.filename:
            csv_bytes = await results_csv.read(MAX_RESULTS_CSV_BYTES + 1)
            if len(csv_bytes) > MAX_RESULTS_CSV_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Training results CSV exceeds the 5 MB limit.",
                )
            if csv_bytes:
                csv_metrics = _parse_results_csv(csv_bytes)

        release_id = uuid.uuid4()
        stored_filename = f"{release_id}.onnx"
        releases_dir = get_model_releases_dir()
        final_path = os.path.join(releases_dir, stored_filename)

        with tempfile.TemporaryDirectory(prefix="ovalens_model_") as tmpdir:
            temp_upload = os.path.join(tmpdir, f"upload{ext}")
            with open(temp_upload, "wb") as out:
                out.write(raw)

            if ext == ".pt":
                onnx_source = _export_pt_to_onnx(temp_upload)
                source_format = "PT_EXPORTED"
            else:
                onnx_source = temp_upload
                source_format = "ONNX"

            profile = _validate_and_profile_onnx(onnx_source)

            merged_metrics: Dict[str, Any] = dict(csv_metrics)
            explicit = {
                "map50": _normalize_pct(map50, "mAP@50"),
                "map50_95": _normalize_pct(map50_95, "mAP@50-95"),
                "precision": _normalize_pct(precision, "Precision"),
                "recall": _normalize_pct(recall, "Recall"),
                "f1": _normalize_pct(f1, "F1 score"),
            }
            for k, v in explicit.items():
                if v is not None:
                    merged_metrics[k] = v
            if epochs is not None:
                if epochs < 1 or epochs > 5000:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Epochs must be between 1 and 5000.",
                    )
                merged_metrics["epochs"] = epochs
            if dataset_summary and dataset_summary.strip():
                merged_metrics["dataset_summary"] = dataset_summary.strip()[:255]
            if (
                "f1" not in merged_metrics
                and isinstance(merged_metrics.get("precision"), (int, float))
                and isinstance(merged_metrics.get("recall"), (int, float))
                and (merged_metrics["precision"] + merged_metrics["recall"]) > 0
            ):
                p_val = merged_metrics["precision"]
                r_val = merged_metrics["recall"]
                merged_metrics["f1"] = round(2 * p_val * r_val / (p_val + r_val), 2)
            merged_metrics["benchmark_ms"] = profile["benchmark_ms"]

            shutil.copy2(onnx_source, final_path)

        record = ModelReleaseModel(
            release_id=release_id,
            version_tag=clean_tag,
            original_filename=orig_name,
            stored_filename=stored_filename,
            source_format=source_format,
            sha256=profile["sha256"],
            file_size_bytes=profile["file_size_bytes"],
            input_shape=profile["input_shape"],
            precision=profile["precision"],
            class_names=profile["class_names"],
            metrics=merged_metrics,
            notes=notes.strip() if notes and notes.strip() else None,
            artifacts_url=clean_artifacts_url,
            notebook_url=clean_notebook_url,
            uploaded_by=actor_email,
        )
        audit_metrics = {k: v for k, v in merged_metrics.items() if k != "training_history"}
        db.add(record)
        db.add(AuditLogModel(
            user_id=actor_id,
            action="MODEL_UPLOADED",
            entity_type="MODEL",
            entity_id=clean_tag,
            details={
                "release_id": str(release_id),
                "source_format": source_format,
                "precision": profile["precision"],
                "sha256": profile["sha256"],
                "artifacts_url": clean_artifacts_url,
                "notebook_url": clean_notebook_url,
                "metrics": audit_metrics,
            },
            ip_address=client_ip,
        ))
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    async def update_release(
        db: Session,
        release_id: uuid.UUID,
        actor_email: str,
        actor_id: Optional[uuid.UUID],
        version_tag: Optional[str] = None,
        notes: Optional[str] = None,
        map50: Optional[str] = None,
        map50_95: Optional[str] = None,
        precision: Optional[str] = None,
        recall: Optional[str] = None,
        f1: Optional[str] = None,
        epochs: Optional[str] = None,
        dataset_summary: Optional[str] = None,
        artifacts_url: Optional[str] = None,
        notebook_url: Optional[str] = None,
        results_csv: Optional[UploadFile] = None,
        client_ip: Optional[str] = None,
    ) -> ModelReleaseModel:
        record = ModelService.get_release(db, release_id)

        if version_tag is not None:
            clean_tag = _validate_version_tag(version_tag)
            if clean_tag != record.version_tag:
                dup = (
                    db.query(ModelReleaseModel)
                    .filter(
                        ModelReleaseModel.version_tag == clean_tag,
                        ModelReleaseModel.release_id != release_id,
                    )
                    .first()
                )
                if dup:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"A model release with version tag '{clean_tag}' already exists.",
                    )
                record.version_tag = clean_tag

        if artifacts_url is not None:
            record.artifacts_url = _validate_optional_url(artifacts_url, "Google Drive / artifacts link")
        if notebook_url is not None:
            record.notebook_url = _validate_optional_url(notebook_url, "Training notebook link")
        if notes is not None:
            record.notes = notes.strip() or None

        merged_metrics: Dict[str, Any] = dict(record.metrics or {})
        if results_csv and results_csv.filename:
            csv_bytes = await results_csv.read(MAX_RESULTS_CSV_BYTES + 1)
            if len(csv_bytes) > MAX_RESULTS_CSV_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Training results CSV exceeds the 5 MB limit.",
                )
            if csv_bytes:
                csv_metrics = _parse_results_csv(csv_bytes)
                merged_metrics.update(csv_metrics)

        for key, label, raw_val in (
            ("map50", "mAP@50", map50),
            ("map50_95", "mAP@50-95", map50_95),
            ("precision", "Precision", precision),
            ("recall", "Recall", recall),
        ):
            provided, val = _parse_optional_pct_form(raw_val, label)
            if provided:
                if val is None:
                    merged_metrics.pop(key, None)
                else:
                    merged_metrics[key] = val

        f1_provided, f1_val = _parse_optional_pct_form(f1, "F1 score")
        if f1_provided:
            if f1_val is None:
                merged_metrics.pop("f1", None)
            else:
                merged_metrics["f1"] = f1_val
        elif (
            "f1" not in merged_metrics
            and isinstance(merged_metrics.get("precision"), (int, float))
            and isinstance(merged_metrics.get("recall"), (int, float))
            and (merged_metrics["precision"] + merged_metrics["recall"]) > 0
        ):
            p_val = merged_metrics["precision"]
            r_val = merged_metrics["recall"]
            merged_metrics["f1"] = round(2 * p_val * r_val / (p_val + r_val), 2)

        epochs_provided, epochs_val = _parse_optional_epochs_form(epochs)
        if epochs_provided:
            if epochs_val is None:
                merged_metrics.pop("epochs", None)
            else:
                merged_metrics["epochs"] = epochs_val

        if dataset_summary is not None:
            cleaned_summary = dataset_summary.strip()[:255]
            if cleaned_summary:
                merged_metrics["dataset_summary"] = cleaned_summary
            else:
                merged_metrics.pop("dataset_summary", None)

        record.metrics = merged_metrics

        for device in db.query(DeviceModel).all():
            sync = dict(device.model_sync or {})
            if sync.get("status") == "PENDING" and sync.get("release_id") == str(release_id):
                sync["version_tag"] = record.version_tag
                sync["metrics"] = merged_metrics
                sync["notes"] = record.notes
                device.model_sync = sync

        audit_metrics = {k: v for k, v in merged_metrics.items() if k != "training_history"}
        db.add(AuditLogModel(
            user_id=actor_id,
            action="MODEL_UPDATED",
            entity_type="MODEL",
            entity_id=record.version_tag,
            details={
                "release_id": str(release_id),
                "updated_by": actor_email,
                "artifacts_url": record.artifacts_url,
                "notebook_url": record.notebook_url,
                "metrics": audit_metrics,
            },
            ip_address=client_ip,
        ))
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def push_to_device(
        db: Session,
        release_id: uuid.UUID,
        device_id: str,
        actor_email: str,
        actor_id: Optional[uuid.UUID],
        client_ip: Optional[str] = None,
    ) -> DeviceModel:
        release = ModelService.get_release(db, release_id)
        device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
        if not device:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")

        existing_sync = dict(device.model_sync or {})
        next_revision = int(existing_sync.get("revision") or 0) + 1
        now_iso = datetime.now(timezone.utc).isoformat()

        device.model_sync = {
            "revision": next_revision,
            "status": "PENDING",
            "release_id": str(release.release_id),
            "version_tag": release.version_tag,
            "original_filename": release.original_filename,
            "source_format": release.source_format,
            "sha256": release.sha256,
            "file_size_bytes": release.file_size_bytes,
            "precision": release.precision,
            "input_shape": release.input_shape,
            "metrics": release.metrics or {},
            "notes": release.notes,
            "download_path": f"{settings.API_V1_STR}/models/{release.release_id}/download",
            "requested_by": actor_email,
            "requested_at": now_iso,
            "responded_by": None,
            "responded_at": None,
            "response_reason": None,
        }
        db.add(AuditLogModel(
            user_id=actor_id,
            action="DEVICE_MODEL_STAGED",
            entity_type="DEVICE",
            entity_id=device_id,
            details={
                "revision": next_revision,
                "release_id": str(release.release_id),
                "version_tag": release.version_tag,
                "sha256": release.sha256,
                "severity": "WARNING",
            },
            ip_address=client_ip,
        ))
        db.commit()
        db.refresh(device)
        return device

    @staticmethod
    def record_device_decision(
        db: Session,
        device_id: str,
        payload: ModelDecisionPayload,
        client_ip: Optional[str] = None,
    ) -> DeviceModel:
        device = db.query(DeviceModel).filter(DeviceModel.device_id == device_id).with_for_update().first()
        if not device:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Device '{device_id}' not found.")

        current_sync = dict(device.model_sync or {})
        if not current_sync or "revision" not in current_sync:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No pending model update exists for this station.",
            )
        if int(current_sync["revision"]) != payload.revision:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Staged model revision mismatch (current {current_sync['revision']}, received {payload.revision}).",
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        responded_by = (payload.operator_name or "").strip() or "Edge operator"
        reason = (payload.reason or "").strip() or None

        current_sync["status"] = payload.decision
        current_sync["responded_by"] = responded_by
        current_sync["responded_at"] = now_iso
        current_sync["response_reason"] = reason
        device.model_sync = current_sync

        if payload.decision == "ACCEPTED":
            applied_ver = (payload.applied_model_version or current_sync.get("version_tag") or "").strip()
            if applied_ver:
                device.model_version = applied_ver[:64]

        db.add(AuditLogModel(
            action=f"DEVICE_MODEL_{payload.decision}",
            entity_type="DEVICE",
            entity_id=device_id,
            details={
                "revision": payload.revision,
                "decision": payload.decision,
                "version_tag": current_sync.get("version_tag"),
                "operator": responded_by,
                "reason": reason,
                "severity": "INFO" if payload.decision == "ACCEPTED" else "WARNING",
            },
            ip_address=client_ip,
        ))
        db.commit()
        db.refresh(device)
        return device

    @staticmethod
    def delete_release(
        db: Session,
        release_id: uuid.UUID,
        actor_email: str,
        actor_id: Optional[uuid.UUID],
        client_ip: Optional[str] = None,
    ) -> None:
        release = ModelService.get_release(db, release_id)
        for device in db.query(DeviceModel).all():
            sync = device.model_sync or {}
            if sync.get("status") == "PENDING" and sync.get("release_id") == str(release_id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot delete release '{release.version_tag}' while station '{device.device_name}' has a pending update for it.",
                )

        filepath = os.path.join(get_model_releases_dir(), release.stored_filename)
        if os.path.isfile(filepath):
            try:
                os.remove(filepath)
            except OSError:
                pass

        tag = release.version_tag
        db.delete(release)
        db.add(AuditLogModel(
            user_id=actor_id,
            action="MODEL_DELETED",
            entity_type="MODEL",
            entity_id=tag,
            details={"release_id": str(release_id), "deleted_by": actor_email, "severity": "WARNING"},
            ip_address=client_ip,
        ))
        db.commit()

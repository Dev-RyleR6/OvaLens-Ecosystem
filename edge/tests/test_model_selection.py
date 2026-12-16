"""TASK-NEW-EDGE-MODEL-V3-01: model choice must preserve explicit overrides."""
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.inference import InferenceEngine


@pytest.mark.parametrize("v3_present", [True, False])
@pytest.mark.parametrize("override", [None, "environment", "argument"])
def test_model_selection_precedence(tmp_path, monkeypatch, v3_present, override):
    monkeypatch.delenv("ONNX_MODEL_PATH", raising=False)
    monkeypatch.setattr(InferenceEngine, "_load_engine", lambda self: None)
    monkeypatch.setattr(InferenceEngine, "_warmup", lambda self: None)
    (tmp_path / "best.onnx").write_bytes(b"old")
    if v3_present:
        (tmp_path / "best_v3.onnx").write_bytes(b"new")
    explicit = tmp_path / "explicit.onnx"
    if override:
        monkeypatch.setenv("ONNX_MODEL_PATH", str(explicit))
    argument = str(tmp_path / "argument.onnx") if override == "argument" else None
    engine = InferenceEngine(weights_dir=str(tmp_path), onnx_path=argument)
    expected = argument or (str(explicit) if override else
                           str(tmp_path / ("best_v3.onnx" if v3_present else "best.onnx")))
    assert engine.onnx_path == expected


def test_invalid_installed_v3_does_not_silently_switch_to_previous_onnx(tmp_path, monkeypatch):
    monkeypatch.delenv("ONNX_MODEL_PATH", raising=False)
    monkeypatch.setattr(InferenceEngine, "_warmup", lambda self: None)
    monkeypatch.setattr("src.core.inference._HAVE_YOLO", False)
    monkeypatch.setattr("src.core.inference._HAVE_ONNX", True)
    load = Mock(side_effect=ValueError("Invalid model contract"))
    monkeypatch.setattr("src.core.inference.ort.InferenceSession", load)
    for name in ("best.onnx", "best_v3.onnx"):
        (tmp_path / name).write_bytes(b"invalid")
    engine = InferenceEngine(weights_dir=str(tmp_path))
    assert load.call_count == 1
    assert load.call_args.args[0] == str(tmp_path / "best_v3.onnx")
    assert not engine.model_contract_verified and not engine.engine_type.startswith("ONNX")


def test_packaged_v3_contract_and_blank_image_require_review():
    import numpy as np
    path = Path(__file__).resolve().parents[1] / "models" / "weights" / "best_v3.onnx"
    engine = InferenceEngine(onnx_path=str(path), conf_threshold=.3, iou_threshold=.45)
    assert engine.model_contract_verified and engine.engine_type.startswith("ONNX")
    assert engine.model_identity["input_type"] == "tensor(float)"
    assert engine.model_identity["classes"] == {0: "Fertile", 1: "Infertile"}
    result = engine.predict(np.zeros((720, 1280, 3), dtype=np.uint8))
    assert result["final_class"] is None
    assert result["routing_action"] == "MANUAL_REVIEW" and result["confidence"] == 0


def test_reload_model_rejects_bad_checksum_and_persists_manifest(tmp_path, monkeypatch):
    import hashlib
    import shutil

    monkeypatch.delenv("ONNX_MODEL_PATH", raising=False)
    src = Path(__file__).resolve().parents[1] / "models" / "weights" / "best_v3.onnx"
    candidate = tmp_path / "deployed" / "v3_candidate.onnx"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, candidate)
    shutil.copy2(src, tmp_path / "best.onnx")

    engine = InferenceEngine(weights_dir=str(tmp_path), conf_threshold=.3, iou_threshold=.45)
    orig_session = engine.onnx_session

    # Bad checksum raises without breaking the live engine
    with pytest.raises(ValueError, match="Checksum mismatch"):
        engine.reload_model(str(candidate), version_tag="v3-bad", expected_sha256="0" * 64)
    assert engine.onnx_session is orig_session
    assert engine.model_contract_verified

    # Valid swap updates active_model.json and survives restart
    real_sha = hashlib.sha256(candidate.read_bytes()).hexdigest()
    ident = engine.reload_model(str(candidate), version_tag="yolov8n-v3.5", expected_sha256=real_sha)
    assert ident["version_tag"] == "yolov8n-v3.5"
    assert (tmp_path / "active_model.json").is_file()

    restarted = InferenceEngine(weights_dir=str(tmp_path), conf_threshold=.3, iou_threshold=.45)
    assert restarted.onnx_path == str(candidate.resolve())
    assert restarted.model_version_tag == "yolov8n-v3.5"


def test_sync_worker_receives_model_update_and_downloads(tmp_path, monkeypatch):
    import hashlib
    import requests
    from src.sync.sync_worker import BackgroundSyncWorker

    src = Path(__file__).resolve().parents[1] / "models" / "weights" / "best_v3.onnx"
    raw = src.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()

    hb_resp = Mock(status_code=200)
    hb_resp.json.return_value = {
        "model_sync": {
            "revision": 4,
            "status": "PENDING",
            "release_id": "rel-123",
            "version_tag": "v3.9-test",
            "sha256": sha,
            "download_path": "/api/v1/models/rel-123/download",
        }
    }
    monkeypatch.setattr(requests, "post", Mock(return_value=hb_resp))
    dl_resp = Mock(status_code=200)
    dl_resp.__enter__ = Mock(return_value=dl_resp)
    dl_resp.__exit__ = Mock(return_value=False)
    dl_resp.iter_content = Mock(return_value=[raw[:4096], raw[4096:]])
    monkeypatch.setattr(requests, "get", Mock(return_value=dl_resp))

    sync = BackgroundSyncWorker(Mock(), api_key="test-key", device_id="STATION-TEST")
    sync._send_heartbeat()
    assert sync.pending_model_update is not None
    assert sync.pending_model_update["version_tag"] == "v3.9-test"

    out_path = sync.download_model_release("/api/v1/models/rel-123/download", sha, "v3.9-test", str(tmp_path))
    assert Path(out_path).is_file()
    assert hashlib.sha256(Path(out_path).read_bytes()).hexdigest() == sha

    assert sync.submit_model_decision(4, "ACCEPTED", operator_name="Op", applied_model_version="v3.9-test") is True
    assert sync.pending_model_update is None

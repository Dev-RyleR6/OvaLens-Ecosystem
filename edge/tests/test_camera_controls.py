"""TASK-NEW-EDGE-CAMERA-PREVIEW-01: camera-only tuning, no physical devices."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys
import threading
import time

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.camera import CameraGrabber
from src.core.camera_controls import (auto_balance_candling_exposure, auto_calibrate_focus,
                                      camera_values, exposure_modes, mode_label,
                                      NUMERIC_CONTROLS, AUTO_CONTROLS)
from src.core.settings import CameraSettings, EdgeSettings, SettingsStore
from src.core.station import EdgeStation


@pytest.mark.parametrize("identity,normalized,expected", [
    ("opencv:0:DSHOW", False, {"On": 1., "Off": 0.}),
    ("opencv:0:V4L2", False, {"On": 3., "Off": 1.}),
    ("opencv:0:V4L2", True, {"On": .75, "Off": .25}),
    ("opencv:0:MSMF", False, {}),
])
def test_auto_exposure_uses_backend_modes(identity, normalized, expected):
    assert exposure_modes(identity, normalized) == expected


def test_control_values_keep_identity_stream_and_saved_custom_mode():
    current = CameraSettings(identity="opencv:0:DSHOW", autofocus=.5, exposure=-6)
    entries = {name: "" for name in NUMERIC_CONTROLS}
    entries.update(brightness="10", sharpness="2")
    modes = {name: "Unchanged" for name in AUTO_CONTROLS}
    modes["autofocus"] = "Saved value"
    result = camera_values(current, entries, modes, exposure_modes(current.identity))
    assert result.identity == current.identity and result.width == 1280 and result.index == 0
    assert result.autofocus == .5 and result.brightness == 10 and result.sharpness == 2
    assert current.exposure == -6 and current.brightness is None
    assert mode_label(.5, {"On": 1., "Off": 0.}) == "Saved value"


@pytest.mark.parametrize("text", ["nan", "inf", "abc"])
def test_bad_numeric_values_never_reach_camera(text):
    entries = {name: "" for name in NUMERIC_CONTROLS}
    entries["focus"] = text
    with pytest.raises(ValueError):
        camera_values(CameraSettings(), entries, {name: "Unchanged" for name in AUTO_CONTROLS}, {})


def test_automatic_modes_clear_inactive_manual_requests():
    entries = {name: "20" for name in NUMERIC_CONTROLS}
    result = camera_values(CameraSettings(), entries, {name: "On" for name in AUTO_CONTROLS}, {"On": 1., "Off": 0.})
    assert result.focus is result.exposure is result.white_balance is None
    assert result.autofocus == result.auto_exposure == result.auto_white_balance == 1
    assert result.gain == 20


def test_camera_only_apply_on_owner_preserves_stream_and_skips_auto_manual_conflict(monkeypatch):
    class Capture:
        def __init__(self):
            self.values, self.calls = {}, []
        def isOpened(self):
            return True
        def getBackendName(self):
            return "DSHOW"
        def set(self, prop, value):
            self.calls.append((prop, value, threading.get_ident()))
            if prop == cv2.CAP_PROP_SHARPNESS:
                return False
            self.values[prop] = value
            return True
        def get(self, prop):
            return self.values.get(prop, 0)
        def read(self):
            time.sleep(.005)
            return True, np.zeros((120, 160, 3), dtype=np.uint8)
        def release(self):
            pass
    capture = Capture()
    monkeypatch.setattr("src.core.camera.cv2.VideoCapture", lambda *args: capture)
    camera = CameraGrabber()
    try:
        camera.apply_settings(CameraSettings())
        capture.calls.clear()
        settings = CameraSettings(autofocus=1, focus=100, auto_exposure=0,
            exposure=-6, brightness=12, sharpness=7)
        report = camera.apply_settings(settings, controls_only=True)
        properties = [p for p, _, _ in capture.calls]
        assert cv2.CAP_PROP_FRAME_WIDTH not in properties and cv2.CAP_PROP_FPS not in properties
        assert cv2.CAP_PROP_FOCUS not in properties
        assert properties.index(cv2.CAP_PROP_AUTO_EXPOSURE) < properties.index(cv2.CAP_PROP_EXPOSURE)
        assert all(owner != threading.get_ident() for _, _, owner in capture.calls)
        assert report["properties"]["brightness"]["status"] == "verified readback"
        assert report["properties"]["sharpness"]["status"] == "rejected / unsupported"
        assert report["properties"]["focus"]["status"] == "inactive while automatic mode is on"
        assert report["exposure_modes"] == {"On": 1., "Off": 0.}
        # Live updates must keep producing new frames, even during repeated edits.
        for brightness in (13, 14, 15):
            settings.brightness = brightness
            live = camera.apply_settings(settings, controls_only=True, live_preview=True)
            deadline = time.monotonic() + .5
            while time.monotonic() < deadline:
                frame = camera.snapshot()
                if frame is not None and frame.settings_revision == live["revision"]:
                    break
                time.sleep(.005)
            assert frame is not None and frame.settings_revision == live["revision"]
            assert camera._discard_frames == 0
    finally:
        camera.stop()


def test_live_preview_rejects_stream_changes_before_opening_device():
    camera = CameraGrabber()
    with pytest.raises(ValueError, match="preserve camera stream"):
        camera._apply_on_worker(CameraSettings(), live_preview=True)


def test_live_frame_handoff_retains_old_revision_until_new_capture():
    camera = CameraGrabber()
    camera._is_running = True
    camera.identity = "opencv:0:DSHOW"
    camera.cap = SimpleNamespace(set=lambda *args: True, get=lambda *args: 0)
    try:
        original = camera._publish(np.zeros((8, 8, 3), dtype=np.uint8))
        report = camera._apply_on_worker(CameraSettings(brightness=10), controls_only=True, live_preview=True)
        held = camera.snapshot()
        assert held is not None and held.sequence == original.sequence
        assert held.settings_revision == original.settings_revision < report["revision"]
        fresh = camera._publish(np.ones((8, 8, 3), dtype=np.uint8))
        assert camera.snapshot().settings_revision == fresh.settings_revision == report["revision"]
        camera._apply_on_worker(CameraSettings(brightness=20), controls_only=True)
        assert camera.snapshot() is None  # Normal settings retain invalidation/settling.
    finally:
        camera._is_running = False


def test_camera_service_saves_only_camera_values_and_does_not_issue_serial_commands(tmp_path):
    settings = EdgeSettings.three_board()
    settings.calibration.settle_ms = 1900
    store = SettingsStore(tmp_path / "settings.json")
    store.save(settings)
    camera = SimpleNamespace(apply_settings=Mock(return_value={"identity": "opencv:0:DSHOW", "properties": {}}))
    station = EdgeStation(camera, Mock(), Mock(load_machine_state=Mock(return_value=None)), "station", store)
    station.boards = SimpleNamespace(conveyor=SimpleNamespace(snapshot=lambda: SimpleNamespace(
        connected=True, identified=True, error=None, telemetry={"BUSY": "0"})), command=Mock())
    controls = CameraSettings(autofocus=0, focus=80, brightness=10)
    station.apply_camera_controls(controls, save=False)
    assert store.load().camera.focus is None
    station.apply_camera_controls(controls, save=True)
    saved = store.load()
    assert saved.camera.focus == 80 and saved.camera.brightness == 10
    assert saved.calibration.settle_ms == 1900 and saved.conveyor_port == "COM5"
    station.boards.command.assert_not_called()
    station.inference.predict.assert_not_called()
    camera.apply_settings.assert_called_with(controls, controls_only=True)
    assert not station.calibrated
    controls.focus = 90
    station.apply_camera_controls(controls, live_preview=True)
    camera.apply_settings.assert_called_with(controls, controls_only=True, live_preview=True)
    assert store.load().camera.focus == 80  # Live preview never persists by itself.


@pytest.mark.parametrize("blocked", ["active", "moving", "device"])
def test_camera_service_rejects_operation_conflicts_before_hardware(tmp_path, blocked):
    camera = SimpleNamespace(apply_settings=Mock())
    station = EdgeStation(camera, Mock(), Mock(load_machine_state=Mock(return_value=None)),
                          "station", SettingsStore(tmp_path / "defaults.json"))
    if blocked == "active":
        station.cycle = SimpleNamespace(active=True)
    if blocked == "moving":
        station.boards = SimpleNamespace(conveyor=SimpleNamespace(snapshot=lambda: SimpleNamespace(
            connected=True, identified=True, error=None, telemetry={"BUSY": "1"})))
    with pytest.raises((RuntimeError, ValueError)):
        station.apply_camera_controls(CameraSettings(index=1 if blocked == "device" else 0))
    camera.apply_settings.assert_not_called()


def test_open_camera_requests_mjpg_and_live_preview_skips_unchanged_controls(monkeypatch):
    class Capture:
        def __init__(self):
            self.values = {}
            self.set_calls = []
            self.get_calls = []
        def isOpened(self):
            return True
        def getBackendName(self):
            return "DSHOW"
        def set(self, prop, value):
            self.set_calls.append((prop, value))
            self.values[prop] = value
            return True
        def get(self, prop):
            self.get_calls.append(prop)
            return self.values.get(prop, 0)
        def read(self):
            time.sleep(.005)
            return True, np.zeros((120, 160, 3), dtype=np.uint8)
        def release(self):
            pass

    capture = Capture()
    monkeypatch.setattr("src.core.camera.cv2.VideoCapture", lambda *args: capture)
    camera = CameraGrabber()
    try:
        camera.apply_settings(CameraSettings(brightness=10))
        # MJPG FOURCC is requested before width/height/fps on open.
        set_props = [p for p, _ in capture.set_calls]
        assert cv2.CAP_PROP_FOURCC in set_props
        assert set_props.index(cv2.CAP_PROP_FOURCC) < set_props.index(cv2.CAP_PROP_FRAME_WIDTH)
        # Re-applying unchanged stream settings should not re-trigger WIDTH/HEIGHT/FPS set().
        capture.set_calls.clear()
        camera.apply_settings(CameraSettings(brightness=12))
        assert cv2.CAP_PROP_FRAME_WIDTH not in [p for p, _ in capture.set_calls]
        # Live preview with only brightness changing only sets/gets brightness.
        capture.set_calls.clear()
        capture.get_calls.clear()
        camera.apply_settings(CameraSettings(brightness=15), controls_only=True, live_preview=True)
        assert [p for p, _ in capture.set_calls] == [cv2.CAP_PROP_BRIGHTNESS]
        assert capture.get_calls == [cv2.CAP_PROP_BRIGHTNESS]
    finally:
        camera.stop()


def test_optical_tunnel_clipping_and_auto_balance_exposure():
    # Bright clipped infertile egg in center inside a dark cradle still flags OVEREXPOSED.
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[35:65, 35:65] = 255  # 900/1600 = 56.25% clipped in center 40% ROI even though mean < 240.
    camera = CameraGrabber()
    camera._is_running = True
    camera.identity = "opencv:0:DSHOW"
    camera._publish(frame)
    diag = camera.calibrate_optical_tunnel()
    assert diag["status"] == "OVEREXPOSED"
    assert diag["clipped_pct"] > 12.0

    # Auto-balance steps exposure/gain down when overexposed until clipping clears.
    steps = []
    def fake_apply(settings):
        steps.append((settings.auto_exposure, settings.exposure, settings.gain, settings.brightness))
        level = 255 if (settings.exposure > -6.0 or settings.gain > 0.0) else 195
        synthetic = np.full((100, 100, 3), 20, dtype=np.uint8)
        synthetic[35:65, 35:65] = level
        rev = camera.settings_revision + 1
        camera.settings_revision = rev
        camera._publish(synthetic)
        return {"revision": rev, "properties": {}}

    start = CameraSettings(identity="opencv:0:DSHOW", auto_exposure=1.0, exposure=-2.0, gain=23.0, brightness=1.0)
    balanced, result, _ = auto_balance_candling_exposure(camera, fake_apply, start, {"On": 1.0, "Off": 0.0})
    assert balanced.auto_exposure == 0.0
    assert balanced.gain == 0.0 and balanced.brightness == 1.0
    assert balanced.exposure <= -6.0
    assert result["status"] == "OPTIMAL" and result["clipped_pct"] < 5.0
    assert len(steps) >= 2

    # Auto-balance also lifts dim settings by preferring fast shutter (-5.0) + gain.
    def fake_apply_dim(settings):
        level = 90 if settings.exposure < -5.0 else min(255, 140 + int(settings.gain * 5))
        synthetic = np.full((100, 100, 3), 20, dtype=np.uint8)
        synthetic[35:65, 35:65] = level
        rev = camera.settings_revision + 1
        camera.settings_revision = rev
        camera._publish(synthetic)
        return {"revision": rev, "properties": {}}

    dim_start = CameraSettings(identity="opencv:0:DSHOW", auto_exposure=0.0, exposure=-9.0, gain=0.0)
    lifted, dim_result, _ = auto_balance_candling_exposure(camera, fake_apply_dim, dim_start, {"On": 1.0, "Off": 0.0})
    camera._is_running = False
    assert lifted.exposure == -5.0 and lifted.gain > 0.0
    assert dim_result["status"] == "OPTIMAL" and 190.0 <= dim_result["p98_luminance"] <= 232.0
    assert "gradient_score" in dim_result and "entropy" in dim_result and "quality_score" in dim_result


def test_dshow_auto_exposure_falls_back_to_025_when_zero_is_rejected(monkeypatch):
    class Driver025:
        def __init__(self):
            self.values = {cv2.CAP_PROP_AUTO_EXPOSURE: 0.75}
        def isOpened(self):
            return True
        def getBackendName(self):
            return "DSHOW"
        def set(self, prop, value):
            if prop == cv2.CAP_PROP_AUTO_EXPOSURE and value in (0.0, 1.0):
                return False
            self.values[prop] = value
            return True
        def get(self, prop):
            return self.values.get(prop, 0.0)
        def read(self):
            time.sleep(.005)
            return True, np.zeros((64, 64, 3), dtype=np.uint8)
        def release(self):
            pass

    driver = Driver025()
    monkeypatch.setattr("src.core.camera.cv2.VideoCapture", lambda *args: driver)
    camera = CameraGrabber()
    try:
        camera.apply_settings(CameraSettings())
        report = camera.apply_settings(CameraSettings(auto_exposure=0.0, exposure=-5.0), controls_only=True)
        assert report["properties"]["auto_exposure"]["actual"] == 0.25
        assert report["properties"]["auto_exposure"]["status"] == "verified readback"
        assert driver.values[cv2.CAP_PROP_EXPOSURE] == -5.0
    finally:
        camera.stop()


def test_measure_focus_and_one_shot_autofocus_sweep():
    # Sharp edge pattern scores much higher than blurred frame.
    sharp = np.zeros((100, 100, 3), dtype=np.uint8)
    sharp[35:65, 45:55] = 220
    sharp[45:55, 35:65] = 220
    blurry = np.full((100, 100, 3), 100, dtype=np.uint8)

    camera = CameraGrabber()
    camera._is_running = True
    camera.identity = "opencv:0:DSHOW"
    camera._publish(blurry)
    blur_score = camera.measure_focus()["score"]
    camera._publish(sharp)
    sharp_score = camera.measure_focus()["score"]
    assert sharp_score > blur_score

    # One-shot autofocus peaks around focus=110 and locks manual focus.
    target_focus = 110.0
    def fake_apply(settings):
        dist = abs((settings.focus or 0.0) - target_focus)
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[35:65, 45:55] = 220
        if dist > 0:
            k = max(3, int(dist // 5) * 2 + 1)
            frame = cv2.GaussianBlur(frame, (k, k), 0)
        rev = camera.settings_revision + 1
        camera.settings_revision = rev
        camera._publish(frame)
        return {"revision": rev, "properties": {"focus": {"status": "verified readback"}}}

    start = CameraSettings(identity="opencv:0:DSHOW", autofocus=1.0, focus=None)
    locked, metrics, _ = auto_calibrate_focus(camera, fake_apply, start, lens_settle_s=0)
    assert locked.autofocus == 0.0
    assert abs(locked.focus - target_focus) <= 10.0
    assert metrics["status"] == "OK" and metrics["score"] > 0

    # Unsupported manual focus restores previous autofocus setting.
    def fake_unsupported(settings):
        return {"revision": camera.settings_revision, "properties": {"focus": {"status": "rejected / unsupported"}}}
    restored, bad_metrics, _ = auto_calibrate_focus(camera, fake_unsupported, start, lens_settle_s=0)
    camera._is_running = False
    assert restored == start
    assert bad_metrics["status"] == "UNSUPPORTED"


def test_rig_defaults_match_candling_auto_lighting_and_dshow_075_sync(monkeypatch):
    import sys as _sys
    for settings in (EdgeSettings.unified_board(), EdgeSettings.three_board()):
        assert settings.camera.auto_exposure in (0.0, 1.0)
        if _sys.platform == "win32":
            assert settings.camera.auto_exposure == 0.0
            assert settings.camera.exposure == -5.0
        assert settings.camera.gain == 28.0
        assert settings.camera.autofocus == 0.0
        assert settings.camera.focus is None
        assert settings.camera.auto_white_balance == 1.0
        assert settings.camera.low_light_compensation is True


def test_stabilize_low_light_boosts_dim_roi_and_respects_toggle():
    camera = CameraGrabber()
    camera.low_light_compensation = True
    # Dim 64x64 BGR frame with warm dark orange egg center (~p90=60)
    dim = np.full((64, 64, 3), 12, dtype=np.uint8)
    dim[16:48, 16:48] = (20, 45, 75)

    stabilized = camera._stabilize_low_light(dim)
    assert stabilized is not None and stabilized.shape == dim.shape and stabilized.dtype == np.uint8
    # Lifted toward p90 target=170 while bounded & smooth
    assert float(np.mean(stabilized[16:48, 16:48])) > float(np.mean(dim[16:48, 16:48]))

    camera.low_light_compensation = False
    raw = camera._stabilize_low_light(dim)
    assert np.array_equal(raw, dim)


def test_discover_cameras_and_dshow_075_sync(monkeypatch):
    from src.core.camera import discover_cameras

    class ProbeCap:
        def __init__(self, idx, backend):
            self.idx = idx
            self.backend = backend
        def isOpened(self):
            return self.idx == 2 and self.backend == cv2.CAP_DSHOW
        def read(self):
            return True, np.zeros((720, 1280, 3), dtype=np.uint8)
        def getBackendName(self):
            return "DSHOW"
        def get(self, prop):
            return 1280 if prop == cv2.CAP_PROP_FRAME_WIDTH else 720
        def release(self):
            pass

    monkeypatch.setattr("src.core.camera.cv2.VideoCapture", lambda idx, backend: ProbeCap(idx, backend))
    monkeypatch.setattr("src.core.camera.sys.platform", "win32")
    found = discover_cameras(max_index=4)
    assert found == [{"index": 2, "identity": "opencv:2:DSHOW", "backend": "DSHOW", "width": 1280, "height": 720}]

    class Driver075:
        def __init__(self):
            self.values = {cv2.CAP_PROP_AUTO_EXPOSURE: 0.75}
            self.exposure_written = False
        def isOpened(self):
            return True
        def getBackendName(self):
            return "DSHOW"
        def set(self, prop, value):
            if prop == cv2.CAP_PROP_AUTO_EXPOSURE and value in (0.0, 1.0):
                return False
            if prop == cv2.CAP_PROP_EXPOSURE:
                self.exposure_written = True
            self.values[prop] = value
            return True
        def get(self, prop):
            return self.values.get(prop, 0.0)
        def read(self):
            time.sleep(.005)
            return True, np.zeros((64, 64, 3), dtype=np.uint8)
        def release(self):
            pass

    driver = Driver075()
    monkeypatch.setattr("src.core.camera.cv2.VideoCapture", lambda *args: driver)
    camera = CameraGrabber()
    try:
        report = camera.apply_settings(CameraSettings(auto_exposure=1.0, exposure=-5.0))
        assert report["properties"]["auto_exposure"]["actual"] == 0.75
        assert report["exposure_modes"] == {"On": 0.75, "Off": 0.25}
        assert report["properties"]["exposure"]["status"] == "inactive while automatic mode is on"
        assert driver.exposure_written is False
    finally:
        camera.stop()

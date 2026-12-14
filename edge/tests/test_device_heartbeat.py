"""Edge liveness is independent of network replay and never changes local scans."""
import sys
import threading
from pathlib import Path
from unittest.mock import Mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.sync.sync_worker import BackgroundSyncWorker


def response(code=200):
    result = Mock(status_code=code)
    if code >= 400:
        result.raise_for_status.side_effect = requests.HTTPError(str(code))
    return result


def worker():
    return BackgroundSyncWorker(Mock(), api_key="test-key", device_id="STATION-TEST")


def test_existing_station_heartbeat_preserves_calibration(monkeypatch):
    post = Mock(return_value=response())
    monkeypatch.setattr(requests, "post", post)
    sync = worker()
    sync.device_status = "SCANNING"
    sync._send_heartbeat()
    assert post.call_count == 1
    assert post.call_args.args[0].endswith('/STATION-TEST/heartbeat')
    assert post.call_args.kwargs['json'] == {'status': 'SCANNING'}
    assert post.call_args.kwargs['timeout'] == 3.0
    assert sync.heartbeat_error is None
    sync.db.mark_scans_synced.assert_not_called()


def test_unknown_station_registers_then_reports_online(monkeypatch):
    post = Mock(side_effect=[response(404), response(), response()])
    monkeypatch.setattr(requests, "post", post)
    sync = worker()
    sync._send_heartbeat()
    assert post.call_count == 3
    assert post.call_args_list[1].args[0].endswith('/devices/register')
    assert post.call_args_list[1].kwargs['json']['device_id'] == 'STATION-TEST'
    assert post.call_args_list[2].kwargs['json'] == {'status': 'ONLINE'}


def test_heartbeat_failure_retains_scans_and_recovers(monkeypatch):
    post = Mock(side_effect=[requests.Timeout(), response()])
    monkeypatch.setattr(requests, "post", post)
    sync = worker()
    sync._send_heartbeat()
    assert 'Timeout' in sync.heartbeat_error
    sync.db.mark_scans_synced.assert_not_called()
    sync._send_heartbeat()
    assert sync.heartbeat_error is None


def test_missing_credentials_never_send_heartbeat(monkeypatch):
    post = Mock()
    monkeypatch.setattr(requests, "post", post)
    sync = worker()
    sync.api_key = ""
    sync._send_heartbeat()
    post.assert_not_called()
    assert 'API_KEY' in sync.heartbeat_error


def test_scan_replay_cannot_starve_heartbeat(monkeypatch):
    syncing = threading.Event()
    release = threading.Event()
    heartbeat = threading.Event()
    sync = worker()

    def stalled_sync():
        syncing.set()
        release.wait(2)

    monkeypatch.setattr(sync, '_perform_sync', stalled_sync)
    monkeypatch.setattr(sync, '_send_heartbeat', heartbeat.set)
    sync.start()
    try:
        assert syncing.wait(1)
        assert heartbeat.wait(1)
    finally:
        release.set()
        sync.stop()
    assert not sync._heartbeat_thread.is_alive()


def test_heartbeat_captures_pending_calibration_and_submits_decisions(monkeypatch):
    def json_response(payload, code=200):
        result = response(code)
        result.json.return_value = payload
        return result

    pending_payload = {
        "status": "ONLINE",
        "calibration_sync": {
            "revision": 3,
            "status": "PENDING",
            "requested": {"speed_us": 2800, "sort_confidence": 0.75},
            "requested_by": "admin@ovalens.fu.edu.ph",
        },
    }
    post = Mock(side_effect=[
        json_response(pending_payload, 200),
        requests.Timeout(),  # offline when operator declines
        json_response({"status": "ok"}, 200),  # flush queued decision on next heartbeat
        json_response({"status": "ONLINE", "calibration_sync": {"revision": 3, "status": "DECLINED"}}, 200),
    ])
    monkeypatch.setattr(requests, "post", post)
    sync = worker()

    # 1. Heartbeat receives pending calibration
    sync._send_heartbeat()
    assert sync.pending_calibration["revision"] == 3
    assert sync.pending_calibration["requested"]["speed_us"] == 2800

    # 2. Operator declines while offline -> queued locally, prompt clears immediately
    sent = sync.submit_calibration_decision(3, "DECLINED", operator_name="Pedro", reason="Locally tuned")
    assert sent is False
    assert sync.pending_calibration is None
    assert len(sync._pending_calibration_decisions) == 1

    # 3. Next heartbeat flushes queued decision before polling heartbeat
    sync._send_heartbeat()
    assert len(sync._pending_calibration_decisions) == 0
    assert sync.pending_calibration is None
    assert post.call_args_list[2].args[0].endswith("/STATION-TEST/calibration-decision")
    assert post.call_args_list[2].kwargs["json"]["decision"] == "DECLINED"
    assert post.call_args_list[2].kwargs["json"]["reason"] == "Locally tuned"


def test_station_apply_calibration_update_validates_and_persists(tmp_path):
    from src.core.settings import SettingsStore
    from src.core.station import EdgeStation

    store = SettingsStore(tmp_path / "edge_settings.json")
    station = EdgeStation(Mock(), Mock(), Mock(), "STATION-TEST", store=store)
    station.calibrated = True

    applied = station.apply_calibration_update({
        "speed_us": 2900,
        "infertile_angle": 135,
        "sort_confidence": 0.78,
        "conveyor_speed_cm_s": 14.5,
    })
    assert applied["speed_us"] == 2900
    assert applied["infertile_angle"] == 135
    assert applied["sort_confidence"] == 0.78
    assert station.calibrated is False  # Requires fresh physical verification
    reloaded = store.load()
    assert reloaded.calibration.speed_us == 2900
    assert reloaded.calibration.infertile_angle == 135
    assert reloaded.detection.sort_confidence == 0.78

    # Reject invalid values (below 0.70 sort floor)
    import pytest
    with pytest.raises(ValueError):
        station.apply_calibration_update({"sort_confidence": 0.50})

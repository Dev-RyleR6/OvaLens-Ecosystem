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


def test_developer_server_settings_persist_reconfigure_and_probe(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    import pytest
    from src.core.settings import EdgeSettings, SettingsStore
    from src.core.station import EdgeStation

    # Legacy JSON without 'server' section loads cleanly with defaults
    legacy_path = tmp_path / "edge_settings.json"
    legacy_payload = EdgeSettings.unified_board().snapshot()
    legacy_payload.pop("server")
    legacy_path.write_text(json.dumps(legacy_payload), encoding="utf-8")

    store = SettingsStore(legacy_path)
    loaded = store.load()
    assert loaded.server.api_base_url == "http://localhost:8000"
    assert loaded.server.dev_mode is False

    station = EdgeStation(Mock(), Mock(), Mock(), "STATION-TEST", store=store)
    station.calibrated = True
    updated = station.apply_server_settings(
        {
            "api_base_url": "http://192.168.1.44:8000/",
            "api_key": "dev-edge-key",
            "device_id": "STATION-DEV-02",
            "dev_mode": True,
        },
        save=True,
    )
    assert updated.api_base_url == "http://192.168.1.44:8000"
    assert updated.dev_mode is True
    assert station.calibrated is True  # Changing server target does not invalidate hardware calibration
    reloaded = store.load()
    assert reloaded.server.api_base_url == "http://192.168.1.44:8000"
    assert reloaded.server.api_key == "dev-edge-key"
    assert reloaded.server.device_id == "STATION-DEV-02"

    # Reject invalid server URL scheme
    with pytest.raises(ValueError):
        station.apply_server_settings({"api_base_url": "ftp://invalid", "dev_mode": True})

    # BackgroundSyncWorker live server switch clears stale session registration cache
    db = Mock()
    worker = BackgroundSyncWorker(db, "http://localhost:8000", "initial-key", device_id="STATION-01-RP5")
    worker._registered_sessions.add("sess-1")
    worker._is_online = True
    worker.configure_server(updated.api_base_url, updated.api_key, device_id=updated.device_id)
    assert worker.api_base_url == "http://192.168.1.44:8000"
    assert worker.api_key == "dev-edge-key"
    assert worker.device_id == "STATION-DEV-02"
    assert worker._registered_sessions == set()
    assert worker._is_online is False

    monkeypatch.setattr(
        "src.sync.sync_worker.requests.get",
        lambda url, timeout=3.0: SimpleNamespace(status_code=200),
    )
    probe = BackgroundSyncWorker.probe_server_health("http://192.168.1.44:8000/")
    assert probe["ok"] is True
    assert probe["status_code"] == 200
    assert probe["url"] == "http://192.168.1.44:8000"

    # Operator auth probe catches missing or rejected API keys explicitly
    missing_auth = BackgroundSyncWorker.probe_operator_auth("http://192.168.1.44:8000", "")
    assert missing_auth["ok"] is False and "API_KEY" in missing_auth["error"]

    monkeypatch.setattr(
        "src.sync.sync_worker.requests.get",
        lambda url, headers=None, timeout=3.0: SimpleNamespace(
            status_code=200 if (headers or {}).get("X-API-Key") == "dev-edge-key" else 401
        ),
    )
    assert BackgroundSyncWorker.probe_operator_auth("http://192.168.1.44:8000", "wrong")["status_code"] == 401
    assert BackgroundSyncWorker.probe_operator_auth("http://192.168.1.44:8000", "dev-edge-key")["ok"] is True

    # fetch_active_batches surfaces transport/HTTP failure reason instead of silent pass
    import requests as _req
    def fail_batches(*args, **kwargs):
        raise _req.ConnectionError("refused")
    monkeypatch.setattr("src.sync.sync_worker.requests.get", fail_batches)
    batch_db = SimpleNamespace(get_synced_batch_ids=lambda limit=100: [], list_available_batches=lambda: [], cache_batches=lambda rows: None)
    w2 = BackgroundSyncWorker(batch_db, "http://192.168.1.44:8000", "dev-edge-key")
    w2.fetch_active_batches()
    assert w2.last_batch_fetch_error and "ConnectionError" in w2.last_batch_fetch_error

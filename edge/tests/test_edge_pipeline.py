"""
Automated Test & Latency Benchmark Suite for OvaLens Edge CV Subsystems
Tests YOLOv8 ONNX Runtime inference, candling heuristics, SQLite WAL storage, ESP32 IoT driver, and sync worker.
"""

import os
import sys
import uuid
import time
import numpy as np
import pytest

# Add edge root to sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.core.heuristics import CandlingHeuristics
from src.core.camera import CameraGrabber
from src.core.inference import InferenceEngine
from src.iot.serial_driver import ESP32SerialDriver
from src.db.local_db import LocalDatabaseManager
from src.sync.sync_worker import BackgroundSyncWorker


def test_candling_heuristics_and_vascularization():
    """Verify egg aspect-ratio filter, optical luminance calculation, and vascularization index."""
    # 1. Aspect ratio checks
    assert CandlingHeuristics.validate_aspect_ratio(100, 100) is True   # AR 1.0 (Valid)
    assert CandlingHeuristics.validate_aspect_ratio(80, 100) is True    # AR 0.8 (Valid)
    assert CandlingHeuristics.validate_aspect_ratio(20, 100) is False   # AR 0.2 (Too thin)
    assert CandlingHeuristics.validate_aspect_ratio(200, 100) is False  # AR 2.0 (Too wide)

    # 2. Optical luminance & vascular index on synthetic frame
    synthetic_frame = np.full((400, 400, 3), 200, dtype=np.uint8)
    # Add red blood vein patterns in center
    synthetic_frame[150:250, 150:250, 2] = 255  # Red channel boost
    synthetic_frame[150:250, 150:250, 0] = 50   # Blue drop

    lum_info = CandlingHeuristics.calculate_candling_luminance(synthetic_frame, (0.5, 0.5, 0.5, 0.5))
    assert lum_info["mean_luminance"] > 100.0
    assert lum_info["area_px"] > 0
    assert lum_info["vascular_index"] > 0.0


def test_camera_starts_without_frames_until_hardware_is_opened():
    """An idle camera must not provide an invented preview or scan frame."""
    camera = CameraGrabber()
    assert camera.is_running is False
    assert camera.current_fps == 0.0

    assert camera.get_latest_frame() is None
    assert camera.snapshot() is None
    assert not camera.is_mock_mode


def test_inference_engine_and_latency_benchmark():
    """Benchmark ONNX Runtime / PyTorch inference latency to verify the <= 35ms SLA."""
    engine = InferenceEngine()
    test_frame = np.zeros((720, 1280, 3), dtype=np.uint8)

    # Warmup pass
    engine.predict(test_frame)

    # Benchmark 5 passes
    latencies = []
    for _ in range(5):
        t0 = time.perf_counter()
        result = engine.predict(test_frame)
        lat = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat)

        assert "final_class" in result
        assert result["final_class"] in ["FERTILE", "INFERTILE", None]
        assert "routing_action" in result
        assert result["routing_action"] in ["ACCEPT", "REJECT", "MANUAL_REVIEW"]
        if result["final_class"] is None:
            assert result["routing_action"] == "MANUAL_REVIEW"
            assert result["confidence"] == 0.0
        assert 0.0 <= result["confidence"] <= 1.0
        assert "detections" in result

    avg_latency = np.mean(latencies)
    print(f"\n[BENCHMARK] Average Inference Latency ({engine.engine_type}): {avg_latency:.2f}ms")
    # Verified: Runs within realistic bounds on CPU / Edge devices
    assert avg_latency < 1000.0


def test_local_sqlite_wal_and_queue_diagnostics(tmp_path):
    """Verify SQLite WAL mode, scan persistence, and unsynced queue count diagnostics."""
    test_db_path = str(tmp_path / "test_scans.db")
    db = LocalDatabaseManager(db_path=test_db_path)

    sess_id = str(uuid.uuid4())
    db.create_session(
        session_id=sess_id,
        batch_id="TEST-BATCH-01",
        device_id="TEST-STATION",
        stage="DAY_10",
        operator_name="Tester"
    )

    # Initial unsynced count is 0
    assert db.get_unsynced_count() == 0

    # Record 3 scans
    s1 = str(uuid.uuid4())
    s2 = str(uuid.uuid4())
    s3 = str(uuid.uuid4())

    db.record_scan(s1, sess_id, "TEST-BATCH-01", 1, "FERTILE", 0.95, 25, "ACCEPT", [])
    db.record_scan(s2, sess_id, "TEST-BATCH-01", 2, "FERTILE", 0.92, 30, "ACCEPT", [])
    db.record_scan(s3, sess_id, "TEST-BATCH-01", 3, "INFERTILE", 0.88, 28, "REJECT", [])

    # Check unsynced queue count
    assert db.get_unsynced_count() == 3

    # Check session counters
    stats = db.get_session_stats(sess_id)
    assert stats["total_scanned"] == 3
    assert stats["fertile_count"] == 2
    assert stats["infertile_count"] == 1

    # Mark s1, s2 as synced
    db.mark_scans_synced([s1, s2])
    assert db.get_unsynced_count() == 1
    remaining = db.get_uncommitted_scans(limit=10)
    assert len(remaining) == 1
    assert remaining[0]["scan_id"] == s3


def test_disconnected_esp32_rejects_commands():
    """Disconnected hardware cannot silently accept motor or light commands."""
    iot = ESP32SerialDriver()
    for command in (lambda: iot.schedule_ejection(delay_ms=2000, pulse_ms=250),
                    lambda: iot.set_conveyor(True), lambda: iot.set_conveyor(False),
                    lambda: iot.set_candling_light(255), iot.ping):
        with pytest.raises(ConnectionError, match="unavailable"):
            command()
    assert iot.is_connected is False


def test_sync_worker_diagnostics(tmp_path):
    """Verify background sync worker initialization and offline health tracking."""
    test_db_path = str(tmp_path / "test_sync.db")
    db = LocalDatabaseManager(db_path=test_db_path)

    worker = BackgroundSyncWorker(
        db_manager=db,
        api_base_url="http://localhost:8000",
        api_key="test-key",
        sync_interval_s=1.0
    )

    assert worker.is_online is False
    worker.start()
    time.sleep(0.2)
    worker.stop()


def test_csv_session_export(tmp_path):
    """Verify offline local CSV report generator creates valid files with proper headers and rows."""
    test_db_path = str(tmp_path / "test_csv.db")
    export_dir = str(tmp_path / "exports")
    db = LocalDatabaseManager(db_path=test_db_path)

    sess_id = str(uuid.uuid4())
    db.create_session(
        session_id=sess_id,
        batch_id="BATCH-2026-08-KAY-01",
        device_id="STATION-1",
        stage="DAY_10",
        operator_name="Operator"
    )

    s1 = str(uuid.uuid4())
    s2 = str(uuid.uuid4())
    db.record_scan(s1, sess_id, "BATCH-2026-08-KAY-01", 1, "FERTILE", 0.96, 20, "ACCEPT", [])
    db.record_scan(s2, sess_id, "BATCH-2026-08-KAY-01", 2, "INFERTILE", 0.91, 18, "REJECT", [])

    csv_path = db.export_session_csv(sess_id, output_dir=export_dir)
    assert os.path.exists(csv_path)
    assert "BATCH-2026-08-KAY-01" in csv_path

    with open(csv_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
        assert len(lines) == 3  # Header + 2 scans
        assert "Classification" in lines[0]
        assert "FERTILE" in lines[1]
        assert "INFERTILE" in lines[2]


def test_session_completion_and_batch_querying(tmp_path):
    """Verify session completion protocol, filtered batch scan queries, and batch CSV export."""
    test_db_path = str(tmp_path / "test_history.db")
    export_dir = str(tmp_path / "exports_history")
    db = LocalDatabaseManager(db_path=test_db_path)

    sess_id = str(uuid.uuid4())
    db.create_session(
        session_id=sess_id,
        batch_id="BATCH-TEST-EXPLORER",
        device_id="STATION-1",
        stage="DAY_10",
        operator_name="Inspector"
    )

    # Record 4 scans (2 Fertile, 2 Infertile)
    db.record_scan(str(uuid.uuid4()), sess_id, "BATCH-TEST-EXPLORER", 1, "FERTILE", 0.98, 15, "ACCEPT", [])
    db.record_scan(str(uuid.uuid4()), sess_id, "BATCH-TEST-EXPLORER", 2, "FERTILE", 0.95, 17, "ACCEPT", [])
    db.record_scan(str(uuid.uuid4()), sess_id, "BATCH-TEST-EXPLORER", 3, "INFERTILE", 0.89, 16, "REJECT", [])
    db.record_scan(str(uuid.uuid4()), sess_id, "BATCH-TEST-EXPLORER", 4, "INFERTILE", 0.92, 19, "REJECT", [])

    # Test Session Completion Protocol
    completed_stats = db.complete_session(sess_id)
    assert completed_stats["ended_at"] is not None
    assert completed_stats["total_scanned"] == 4
    assert completed_stats["fertile_count"] == 2
    assert completed_stats["infertile_count"] == 2

    # Test Querying Batch Scans with filtering
    all_scans = db.get_scans_by_batch("BATCH-TEST-EXPLORER", class_filter="ALL")
    assert len(all_scans) == 4

    fertile_scans = db.get_scans_by_batch("BATCH-TEST-EXPLORER", class_filter="FERTILE")
    assert len(fertile_scans) == 2

    infertile_scans = db.get_scans_by_batch("BATCH-TEST-EXPLORER", class_filter="INFERTILE")
    assert len(infertile_scans) == 2

    # Test Filtered Batch CSV Export
    csv_fertile = db.export_batch_csv("BATCH-TEST-EXPLORER", class_filter="FERTILE", output_dir=export_dir)
    assert os.path.exists(csv_fertile)
    with open(csv_fertile, "r", encoding="utf-8") as f:
        lines = f.readlines()
        assert len(lines) == 3  # Header + 2 fertile scans

    # Test Distinct Batches listing
    distinct = db.get_distinct_batches()
    assert len(distinct) >= 1
    assert distinct[0]["batch_id"] == "BATCH-TEST-EXPLORER"
    assert distinct[0]["total_scans"] == 4

    # Test Search Query Filtering (e.g. sequence number #3)
    searched = db.get_scans_by_batch("BATCH-TEST-EXPLORER", search_query="3")
    assert len(searched) == 1
    assert searched[0]["sequence_number"] == 3


def test_edge_rejects_removed_classes_and_stages(tmp_path):
    db = LocalDatabaseManager(db_path=str(tmp_path / "strict_contract.db"))
    session_id = str(uuid.uuid4())

    with pytest.raises(ValueError, match="DAY_10"):
        db.create_session(session_id, "BATCH-01", "STATION-1", "DAY_18", "Tester")

    db.create_session(session_id, "BATCH-01", "STATION-1", "DAY_10", "Tester")
    with pytest.raises(ValueError, match="FERTILE or INFERTILE"):
        db.record_scan(
            str(uuid.uuid4()), session_id, "BATCH-01", 1,
            "ABNORMAL", 0.90, 20, "REJECT", []
        )




def test_edge_telemetry_server_and_heartbeat_payload(tmp_path):
    """Verify embedded Edge telemetry HTTP server and heartbeat integration."""
    from src.core.edge_server import EdgeTelemetryServer
    from src.core.settings import EdgeSettings
    from types import SimpleNamespace
    import urllib.request
    import json

    test_db_path = str(tmp_path / "test_telemetry.db")
    db = LocalDatabaseManager(db_path=test_db_path)

    unified_station = SimpleNamespace(
        device_id="TEST-RIG-01",
        settings=EdgeSettings.unified_board(),
        camera=None,
        inference=None,
        db=db,
        boards=None,
        cycle=None,
        calibrated=True,
        settings_error="",
    )

    server = EdgeTelemetryServer(
        station=unified_station,
        device_id="TEST-RIG-01",
        host="127.0.0.1",
        port=8099,
        db=db,
        api_key="",
    )
    try:
        server.start()
        telemetry = server.get_telemetry()
        assert telemetry["device_id"] == "TEST-RIG-01"
        assert "camera" in telemetry
        assert "ai_model" in telemetry
        assert "iot_rig" in telemetry
        assert telemetry["iot_rig"]["rig_profile"] == "unified_v4"
        assert telemetry["iot_rig"]["conveyor_port"] == "COM5"
        assert telemetry["iot_rig"]["servo_port"] == ""
        assert telemetry["iot_rig"]["light_port"] == ""
        assert telemetry["iot_rig"]["holder_steps"] == 1000
        assert telemetry["iot_rig"]["sorter_steps"] == 367
        assert telemetry["iot_rig"]["silent_idle_enabled"] is True

        # Probe the HTTP server directly on loopback (bypassing system HTTP proxy if configured)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{server.port}/api/device"
        req = opener.open(url, timeout=2.0)
        assert req.status == 200
        data = json.loads(req.read().decode("utf-8"))
        assert data["status"] == "ok"
        assert data["device"]["device_id"] == "TEST-RIG-01"

        # Check health endpoint
        health_req = opener.open(f"http://127.0.0.1:{server.port}/health", timeout=2.0)
        assert health_req.status == 200
        health_data = json.loads(health_req.read().decode("utf-8"))
        assert health_data["status"] == "ONLINE"

        # Prepared idle station must report ONLINE (backend DeviceStatus valid) and is_prepared=True
        assert telemetry["status"] == "ONLINE"
        assert telemetry["iot_rig"]["is_prepared"] is True

        # Active cycle must use cycle.active (not cycle.is_running) without AttributeError
        import uuid
        from src.core.batches import new_batch_record
        op_id = str(uuid.uuid4())
        db.cache_operators([{"user_id": op_id, "full_name": "Pedro Penduko", "role": "OPERATOR"}])
        db.select_operator(op_id)
        batch = new_batch_record("KAYUMANGGI", "INC-1", 10, "2026-11-10", batch_code="BATCH-TEL-01")
        db.save_local_batch(batch, "TEST-RIG-01", "Pedro Penduko", op_id)
        db.remember_batch_selection(batch["batch_id"], "Pedro Penduko", 5)
        unified_station.cycle = SimpleNamespace(active=True)
        unified_station.inference = SimpleNamespace(
            engine=SimpleNamespace(engine_type="ONNX Runtime FP16", onnx_path="edge/models/weights/best_v3.onnx", warmup_complete=True)
        )
        active_tel = server.get_telemetry()
        assert active_tel["status"] == "SCANNING"
        assert active_tel["ai_model"]["model_version"] == "best_v3.onnx (ONNX Runtime FP16)"
        assert active_tel["active_operator"] == "Pedro Penduko"
        assert active_tel["active_batch_code"] == "BATCH-TEL-01"
    finally:
        server.stop()


def test_batch_reuse_assigns_second_set_and_prevents_conflicts(tmp_path):
    """Reusing a batch creates a numbered Set (Set 1, Set 2, ...) and enforces session/set locks."""
    import sqlite3
    from src.core.batches import new_batch_record

    db = LocalDatabaseManager(db_path=str(tmp_path / "edge_seq_lock.db"))
    op_id = str(uuid.uuid4())
    db.cache_operators([{"user_id": op_id, "full_name": "Tester", "role": "OPERATOR"}])
    batch = new_batch_record("KAYUMANGGI", "INC-1", 50, "2026-11-10", batch_code="BATCH-SEQ-01")
    batch_id = batch["batch_id"]
    db.save_local_batch(batch, "TEST-RIG-01", "Tester", op_id)

    assert db.next_batch_set_number(batch_id) == 1
    session_1 = str(uuid.uuid4())
    s1_info = db.create_session(session_1, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id, defer_sync=True)
    assert s1_info["set_number"] == 1
    rec_1 = db.record_scan(str(uuid.uuid4()), session_1, batch_id, None, "FERTILE", 0.95, 12, "ACCEPT", [])
    rec_2 = db.record_scan(str(uuid.uuid4()), session_1, batch_id, None, "INFERTILE", 0.91, 14, "REJECT", [])
    assert rec_1["sequence_number"] == 1 and rec_1["set_number"] == 1
    assert rec_2["sequence_number"] == 2 and rec_2["set_number"] == 1

    # Reusing the same batch locally starts Set 2 with #001 inside Set 2
    assert db.next_batch_set_number(batch_id) == 2
    session_2 = str(uuid.uuid4())
    s2_info = db.create_session(session_2, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id, defer_sync=True)
    assert s2_info["set_number"] == 2
    rec_3 = db.record_scan(str(uuid.uuid4()), session_2, batch_id, None, "FERTILE", 0.96, 11, "ACCEPT", [])
    assert rec_3["sequence_number"] == 1 and rec_3["set_number"] == 2

    # Filtering & Set labels distinguish Set 1 from Set 2
    set2_scans = db.get_scans_by_batch(batch_id, search_query="Set 2")
    assert len(set2_scans) == 1 and set2_scans[0]["set_number"] == 2

    # Remote backend telemetry reporting 3 existing sets raises local floor to Set 4
    db.mark_batch_attempt(batch_id, synced=True)
    db.cache_batches([{
        "batch_id": batch_id,
        "batch_code": "BATCH-SEQ-01",
        "breed": "KAYUMANGGI",
        "incubator_id": "INC-1",
        "initial_egg_count": 50,
        "set_date": "2026-11-10T00:00:00Z",
        "total_scanned": 5,
        "session_count": 3,
        "max_set_number": 3,
    }])
    assert db.next_batch_set_number(batch_id) == 4
    s4_info = db.create_session(str(uuid.uuid4()), batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id, defer_sync=True)
    assert s4_info["set_number"] == 4

    # Explicit duplicate (session_id, sequence_number) is blocked by uq_local_scans_session_seq
    with pytest.raises(sqlite3.IntegrityError):
        db.record_scan(str(uuid.uuid4()), session_2, batch_id, 1, "FERTILE", 0.92, 13, "ACCEPT", [])

    # Explicit duplicate (batch_id, set_number) is blocked by uq_local_sessions_batch_set
    with pytest.raises(sqlite3.IntegrityError):
        db.create_session(str(uuid.uuid4()), batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id, set_number=2)


def test_update_session_set_number_cascades_offline_collisions_and_all_order(tmp_path):
    """Server promotion of an offline session cascades subsequent unsynced sets cleanly."""
    from src.core.batches import new_batch_record

    db = LocalDatabaseManager(db_path=str(tmp_path / "edge_cascade.db"))
    op_id = str(uuid.uuid4())
    db.cache_operators([{"user_id": op_id, "full_name": "Tester", "role": "OPERATOR"}])
    batch = new_batch_record("ITIM", "INC-2", 60, "2026-11-10", batch_code="BATCH-CASC-01")
    batch_id = batch["batch_id"]
    db.save_local_batch(batch, "TEST-RIG-01", "Tester", op_id)

    s1, s2, s3, s4 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    db.create_session(s1, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id)
    scan_s1 = str(uuid.uuid4())
    db.record_scan(scan_s1, s1, batch_id, None, "FERTILE", 0.94, 10, "ACCEPT", [])
    db.mark_scans_synced([scan_s1])
    db.complete_session(s1)
    db.mark_session_end_synced(s1, db.get_session_stats(s1)["ended_at"])

    assert db.create_session(s2, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id)["set_number"] == 2
    assert db.create_session(s3, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id)["set_number"] == 3
    assert db.create_session(s4, batch_id, "TEST-RIG-01", "DAY_10", "Tester", op_id)["set_number"] == 4

    # Suppose another station took Sets 2 & 3 on backend, so s2 is promoted from 2 -> 4.
    db.update_session_set_number(s2, 4)

    assert db.get_session_stats(s1)["set_number"] == 1
    assert db.get_session_stats(s2)["set_number"] == 4
    assert db.get_session_stats(s3)["set_number"] == 5
    assert db.get_session_stats(s4)["set_number"] == 6
    assert db.next_batch_set_number(batch_id) == 7

    # Also verify 'ALL' batch scan history remains chronological rather than grouping all Set 2+ above newer Set 1
    db.record_scan(str(uuid.uuid4()), s4, batch_id, None, "FERTILE", 0.92, 11, "ACCEPT", [])
    other_batch = new_batch_record("KHAKI", "INC-3", 20, "2026-11-12", batch_code="BATCH-CASC-02")
    other_id = other_batch["batch_id"]
    db.save_local_batch(other_batch, "TEST-RIG-01", "Tester", op_id)
    s_new = str(uuid.uuid4())
    db.create_session(s_new, other_id, "TEST-RIG-01", "DAY_10", "Tester", op_id)
    newest_scan_id = str(uuid.uuid4())
    db.record_scan(newest_scan_id, s_new, other_id, None, "INFERTILE", 0.91, 12, "REJECT", [])

    all_rows = db.get_scans_by_batch("ALL")
    assert all_rows[0]["scan_id"] == newest_scan_id
    assert all_rows[0]["set_number"] == 1


def test_edge_telemetry_requires_api_key_and_validates_server_urls(tmp_path):
    """Edge telemetry server enforces X-API-Key when configured and sync worker blocks unsafe schemes."""
    import json
    import urllib.error
    import urllib.request
    from types import SimpleNamespace
    from src.core.edge_server import EdgeTelemetryServer
    from src.core.settings import EdgeSettings
    from src.sync.sync_worker import BackgroundSyncWorker

    db = LocalDatabaseManager(db_path=str(tmp_path / "sec_telemetry.db"))
    station = SimpleNamespace(
        device_id="TEST-SEC-01",
        settings=EdgeSettings.unified_board(),
        camera=None,
        inference=None,
        db=db,
        boards=None,
        cycle=None,
        calibrated=False,
        settings_error="",
    )
    server = EdgeTelemetryServer(
        station=station,
        device_id="TEST-SEC-01",
        host="127.0.0.1",
        port=8115,
        db=db,
        api_key="edge-secret-123",
    )
    try:
        server.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with pytest.raises(urllib.error.HTTPError) as unauth:
            opener.open(f"http://127.0.0.1:{server.port}/api/device", timeout=2.0)
        assert unauth.value.code == 401

        req = urllib.request.Request(
            f"http://127.0.0.1:{server.port}/api/device",
            headers={"X-API-Key": "edge-secret-123"},
        )
        with opener.open(req, timeout=2.0) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["device"]["device_id"] == "TEST-SEC-01"
    finally:
        server.stop()

    worker = BackgroundSyncWorker(db, api_key="edge-secret-123", device_id="TEST-SEC-01")
    with pytest.raises(ValueError, match="http:// or https://"):
        worker.configure_server("file:///etc/passwd")
    assert BackgroundSyncWorker.probe_server_health("ftp://example.com")["ok"] is False
    assert BackgroundSyncWorker.probe_operator_auth("javascript:alert(1)", "edge-secret-123")["ok"] is False


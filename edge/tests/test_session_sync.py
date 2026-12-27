"""TASK-NEW-EDGE-SESSION-SYNC-01: closed runs, missing batches and replay fairness."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from pathlib import Path
import sqlite3
import sys

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.db.local_db import LocalDatabaseManager
from src.sync.sync_worker import BackgroundSyncWorker
from test_camera_preview_ui import preview_app
from test_startup_config import hidden_ui
from test_live_camera_ui import pump


def response(body, status=200):
    return SimpleNamespace(status_code=status, json=lambda: body)


class Backend:
    def __init__(self, db, monkeypatch):
        self.db, self.sessions, self.scans = db, {}, {}
        self.missing, self.calls, self.end_failure = set(), [], None
        monkeypatch.setattr("src.sync.sync_worker.requests.post", self.post)
        monkeypatch.setattr("src.sync.sync_worker.requests.put", self.put)
        monkeypatch.setattr("src.sync.sync_worker.requests.get", lambda *a, **k: response({}))

    def post(self, url, **kwargs):
        self.calls.append(url)
        data = kwargs["json"]
        if url.endswith("/sessions"):
            if data["batch_id"] in self.missing:
                return response({}, 404)
            self.sessions.setdefault(data["session_id"], {**data, "total_scanned": 0, "ended_at": None})
            return response(self.sessions[data["session_id"]])
        rows = data["scans"]
        inserted = 0
        for row in rows:
            if row["scan_id"] not in self.scans:
                self.scans[row["scan_id"]] = row
                self.sessions[row["session_id"]]["total_scanned"] += 1
                inserted += 1
        return response({"status": "success", "total_received": len(rows),
                         "synced_count": inserted, "duplicates_ignored": len(rows) - inserted})

    def put(self, url, **kwargs):
        self.calls.append(url)
        session_id = url.split("/")[-2]
        assert not self.db.get_uncommitted_scans(session_id=session_id)
        body = self.sessions[session_id]
        body["ended_at"] = kwargs["json"]["ended_at"]
        body["mark_batch_candled"] = bool(kwargs["json"].get("mark_batch_candled"))
        if self.end_failure == "lost":
            self.end_failure = None
            raise requests.ConnectionError("committed; response lost")
        if self.end_failure == "wrong_id":
            return response({**body, "session_id": str(uuid4())})
        if self.end_failure == "wrong_time":
            return response({**body, "ended_at": "2026-01-01T00:00:00+00:00"})
        if self.end_failure == "wrong_count":
            return response({**body, "total_scanned": 999})
        if self.end_failure == "missing":
            return response({}, 404)
        return response(body)


def local_run(db, batch="BATCH", count=1, closed=True):
    session_id = str(uuid4())
    db.create_session(session_id, batch, "DEVICE", "DAY_10", "Operator")
    for sequence in range(1, count + 1):
        db.record_scan(str(uuid4()), session_id, batch, sequence, "FERTILE", .8, 8, "ACCEPT", [])
    if closed:
        db.complete_session(session_id)
    return session_id


def test_unsaved_runs_stay_local_until_saved_or_discarded(tmp_path, monkeypatch):
    db = LocalDatabaseManager(tmp_path / "scans.db")
    backend = Backend(db, monkeypatch)
    worker = BackgroundSyncWorker(db, api_key="test")
    photo = tmp_path / "local_scans" / (str(uuid4()) + ".jpg")
    photo.parent.mkdir()
    photo.write_bytes(b"local test photo")
    for run in ("keep", "discard"):
        db.create_session(run, "BATCH", "DEVICE", "DAY_10", "Operator", defer_sync=True)
        scan_id = photo.stem if run == "discard" else str(uuid4())
        db.record_scan(scan_id, run, "BATCH", 1, "FERTILE", .8, 8, "ACCEPT", [],
                       image_path=str(photo) if run == "discard" else None)

    worker._perform_sync()
    worker._sync_scan_records("discard")
    assert not backend.sessions and not backend.scans
    assert len(db.get_uncommitted_scans()) == 2

    assert db.discard_open_session("discard") == 0 and not photo.exists()
    db.complete_session("keep")
    worker._perform_sync()
    assert set(backend.sessions) == {"keep"} and len(backend.scans) == 1
    assert not db.get_session_stats("discard")
    with pytest.raises(ValueError, match="already saved"):
        db.discard_open_session("keep")


def test_station_restart_recovers_interrupted_draft_without_claiming_active_station(tmp_path):
    db = LocalDatabaseManager(tmp_path / "scans.db")
    other = LocalDatabaseManager(db.db_path)
    with db.operator_session():
        db.create_session("interrupted", "BATCH", "DEVICE", "DAY_10", "Operator", defer_sync=True)
        db.record_scan(str(uuid4()), "interrupted", "BATCH", 1, "FERTILE", .8, 8, "ACCEPT", [])
        with pytest.raises(RuntimeError, match="already open"), other.operator_session():
            pytest.fail("A second operator process acquired the station")
        assert not db.get_pending_scan_sessions()
    with other.operator_session():
        assert other.get_session_stats("interrupted")["ended_at"]
        assert other.get_pending_scan_sessions()[0]["session_id"] == "interrupted"


def test_completion_follows_all_metadata_packets_and_survives_restart(tmp_path, monkeypatch):
    db = LocalDatabaseManager(str(tmp_path / "scans.db"))
    session_id = local_run(db, count=51)
    backend = Backend(db, monkeypatch)
    worker = BackgroundSyncWorker(db, api_key="test")
    worker._perform_sync()
    assert len(backend.scans) == 50 and not db.get_session_stats(session_id)["end_synced_at"]
    assert backend.sessions[session_id]["ended_at"] is None
    worker._perform_sync()
    assert len(backend.scans) == 51 and db.get_session_stats(session_id)["end_synced_at"]
    assert backend.sessions[session_id]["ended_at"] == db.get_session_stats(session_id)["ended_at"]
    calls = len(backend.calls)
    BackgroundSyncWorker(LocalDatabaseManager(db.db_path), api_key="test")._perform_sync()
    assert len(backend.calls) == calls


@pytest.mark.parametrize("failure", ["lost", "wrong_id", "wrong_time", "wrong_count", "missing"])
def test_completion_failure_keeps_durable_outbox_without_replaying_scans(tmp_path, monkeypatch, failure):
    db = LocalDatabaseManager(str(tmp_path / "scans.db"))
    session_id = local_run(db)
    backend = Backend(db, monkeypatch)
    backend.end_failure = failure
    worker = BackgroundSyncWorker(db, api_key="test")
    worker._perform_sync()
    assert not db.get_uncommitted_scans()
    assert not db.get_session_stats(session_id)["end_synced_at"]
    assert db.get_session_stats(session_id)["sync_error"] and worker.last_error
    backend.end_failure = None
    before = len([call for call in backend.calls if call.endswith("/sync")])
    BackgroundSyncWorker(LocalDatabaseManager(db.db_path), api_key="test")._perform_sync()
    assert db.get_session_stats(session_id)["end_synced_at"]
    assert len([call for call in backend.calls if call.endswith("/sync")]) == before


def test_missing_batch_is_explicit_and_does_not_starve_other_sessions(tmp_path, monkeypatch):
    db = LocalDatabaseManager(str(tmp_path / "scans.db"))
    missing = [local_run(db, "MISSING") for _ in range(6)]
    ready = local_run(db, "READY")
    backend = Backend(db, monkeypatch)
    backend.missing.add("MISSING")
    worker = BackgroundSyncWorker(db, api_key="test")
    worker._perform_sync()
    assert "MISSING" in worker.last_error and "Dashboard > Batches" in worker.last_error
    worker._perform_sync()
    assert db.get_session_stats(ready)["end_synced_at"]
    assert db.get_unsynced_count() == 6
    assert all(db.get_session_stats(s)["total_scanned"] == 1 for s in missing)
    backend.missing.clear()
    for _ in range(2):
        worker._perform_sync()
    assert not db.get_unsynced_count() and not db.get_pending_session_ends()


def test_pre_upgrade_closed_runs_backfill_and_paused_runs_stay_open(tmp_path, monkeypatch):
    db = LocalDatabaseManager(str(tmp_path / "scans.db"))
    closed = local_run(db)
    opened = local_run(db, closed=False)
    db.mark_scans_synced([row["scan_id"] for row in db.get_uncommitted_scans() if row["session_id"] == closed])
    backend = Backend(db, monkeypatch)
    prior = db.get_session_stats(closed)
    backend.sessions[closed] = {**prior, "total_scanned": 1}
    with sqlite3.connect(db.db_path) as conn:
        for column in ("end_synced_at", "sync_last_attempt_at", "sync_error"):
            conn.execute(f"ALTER TABLE local_sessions DROP COLUMN {column}")
    migrated = LocalDatabaseManager(db.db_path)
    BackgroundSyncWorker(migrated, api_key="test")._perform_sync()
    assert migrated.get_session_stats(closed)["end_synced_at"]
    assert not migrated.get_session_stats(opened)["ended_at"]
    assert backend.sessions[opened]["ended_at"] is None
    assert len(backend.scans) == 1  # Only the previously unsynced open run is sent.


def test_zero_scan_session_finishes_without_fabricating_scans(tmp_path, monkeypatch):
    db = LocalDatabaseManager(str(tmp_path / "scans.db"))
    session_id = local_run(db, count=0)
    backend = Backend(db, monkeypatch)
    BackgroundSyncWorker(db, api_key="test")._perform_sync()
    assert not backend.scans and backend.sessions[session_id]["total_scanned"] == 0
    assert db.get_session_stats(session_id)["end_synced_at"]


def test_saved_office_selection_uses_actual_backend_batch_id(hidden_ui, tmp_path):
    from operator_helpers import select_staff
    app, _, _ = preview_app(tmp_path)
    select_staff(app, "Tester")
    office = {"batch_id": "KAY-SAMPLE-BATCH", "batch_code": "Kay Sample Batch", "breed": "KAYUMANGGI",
        "incubator_id": "INC-1", "initial_egg_count": 1000,
        "set_date": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(), "notes": None}
    def fetch():
        app.db.cache_batches([office])
        return app.db.list_available_batches()
    app.sync_worker.fetch_active_batches = fetch
    app.operator_name = "Tester"
    try:
        app.deiconify()
        app.open_batch_setup_dialog()
        dialog = app._batch_setup_window
        pump(app, lambda: dialog.loaded and "KAY-SAMPLE-BATCH" in dialog.records)
        dialog.mode.set("Choose batch")
        dialog.change_mode("Choose batch")
        dialog.choose("Kay Sample Batch")
        app._animate_modal_close = lambda modal: modal.destroy()
        dialog.save.invoke()
        pump(app, lambda: app.current_batch_id == "KAY-SAMPLE-BATCH")
        assert app.current_batch_id == "KAY-SAMPLE-BATCH"
        assert app.current_breed == "KAYUMANGGI"
    finally:
        app.shutdown()
        if app.winfo_exists():
            app.destroy()


def test_session_end_syncs_batch_candling_confirmation_and_progress(tmp_path, monkeypatch):
    db = LocalDatabaseManager(tmp_path / "scans.db")
    set_day = (datetime.now(timezone.utc) - timedelta(days=11)).isoformat()
    db.cache_batches([{
        "batch_id": "BATCH-PROG-1",
        "batch_code": "BATCH-PROG-1",
        "breed": "ITIM",
        "incubator_id": "INC-2",
        "initial_egg_count": 50,
        "set_date": set_day,
        "notes": None,
        "current_stage": "SETTING",
        "status": "CANDLING_DUE",
        "total_scanned": 20,
    }])
    sid = str(uuid4())
    db.create_session(sid, "BATCH-PROG-1", "DEV-1", "DAY_10", "Tester")
    for seq in range(1, 6):
        db.record_scan(str(uuid4()), sid, "BATCH-PROG-1", seq, "FERTILE", 0.91, 10, "ACCEPT", [])
    # Unsynced 5 local scans + 20 remote synced scans = 25 / 50
    progress_before = db.get_batch_progress("BATCH-PROG-1")
    assert progress_before["total_scanned"] == 25
    assert progress_before["current_stage"] == "SETTING"

    # Partial completion keeps batch SETTING and sends mark_batch_candled=False
    db.complete_session(sid, mark_batch_candled=False)
    backend = Backend(db, monkeypatch)
    worker = BackgroundSyncWorker(db, api_key="test")
    worker._perform_sync()
    assert db.get_session_stats(sid)["end_synced_at"]
    assert backend.sessions[sid]["mark_batch_candled"] is False
    assert db.get_local_batch("BATCH-PROG-1")["current_stage"] == "SETTING"

    # Confirming completion later clears end_synced_at, updates local batch, and replays True to backend
    db.set_session_candling_confirmed(sid, True)
    assert db.get_local_batch("BATCH-PROG-1")["current_stage"] == "DAY_10"
    assert db.get_session_stats(sid)["end_synced_at"] is None
    worker._perform_sync()
    assert db.get_session_stats(sid)["end_synced_at"]
    assert backend.sessions[sid]["mark_batch_candled"] is True


def test_fetch_active_batches_syncs_closed_status_for_cached_batches(tmp_path, monkeypatch):
    db = LocalDatabaseManager(tmp_path / "scans.db")
    set_day = (datetime.now(timezone.utc) - timedelta(days=12)).isoformat()
    db.cache_batches([{
        "batch_id": "BATCH-CLOSE-1",
        "batch_code": "BATCH-CLOSE-1",
        "breed": "ITIM",
        "incubator_id": "INC-3",
        "initial_egg_count": 40,
        "set_date": set_day,
        "notes": None,
        "current_stage": "SETTING",
        "status": "INCUBATING",
        "total_scanned": 0,
    }])

    captured = {}

    def fake_get(url, headers=None, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        return SimpleNamespace(
            status_code=200,
            json=lambda: [{
                "batch_id": "BATCH-CLOSE-1",
                "batch_code": "BATCH-CLOSE-1",
                "breed": "ITIM",
                "incubator_id": "INC-3",
                "initial_egg_count": 40,
                "set_date": set_day,
                "notes": None,
                "current_stage": "COMPLETED",
                "status": "COMPLETED",
                "total_scanned": 40,
            }],
        )

    monkeypatch.setattr("src.sync.sync_worker.requests.get", fake_get)
    worker = BackgroundSyncWorker(db, api_key="test")
    rows = worker.fetch_active_batches()
    assert captured["params"] == {"include_ids": ["BATCH-CLOSE-1"]}
    assert rows[0]["status"] == "COMPLETED"
    assert rows[0]["current_stage"] == "COMPLETED"


def test_override_gate_protects_dual_sort_and_diagnostic_scan(hidden_ui, tmp_path):
    """Completed/overdue batches require override across prepare, dual_v2 start, and diagnostics."""
    from operator_helpers import select_staff
    app, _, _ = preview_app(tmp_path)
    select_staff(app, "Tester")
    try:
        app.deiconify()
        batch_id = "BATCH-OVD-01"
        app._current_batch_meta = {
            "batch_id": batch_id,
            "batch_code": batch_id,
            "breed": "ITIM",
            "incubator_id": "INC-1",
            "initial_egg_count": 30,
            "set_date": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(),
            "current_stage": "DAY_10",
            "status": "INCUBATING",
            "next_set_number": 2,
        }
        app.current_batch_id = batch_id
        app.current_batch_code = batch_id
        app.current_stage = "DAY_10"
        app._batch_record_ready = True
        app._batch_override_required = True
        app._batch_override_confirmed = False

        prompted = []
        app._confirm_current_batch_override = lambda parent, availability, *, on_override: prompted.append((parent, availability["unavailable"], on_override))

        # Manual diagnostic scan must trigger the override check without starting camera
        app.trigger_candling_scan()
        assert len(prompted) == 1
        assert prompted[0][0] is app
        assert prompted[0][1] is True
        assert not app._scan_busy

        # dual_v2 toggle_auto_session must also trigger the override check before starting hardware
        app.station.settings.rig_profile = "dual_v2"
        app.station.calibrated = True
        app.setup_inspected.set(True)
        app.toggle_auto_session()
        assert len(prompted) == 2
        assert prompted[1][0] is app
    finally:
        app.shutdown()
        if app.winfo_exists():
            app.destroy()

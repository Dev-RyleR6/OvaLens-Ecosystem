import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_station_operator_roster_is_minimal_authenticated_and_includes_active_roles():
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.user import UserModel, UserRole
    identities = [uuid4() for _ in range(4)]
    try:
        with SessionLocal() as db:
            for index, role in enumerate([UserRole.ADMIN, UserRole.MANAGER, UserRole.OPERATOR, UserRole.OPERATOR]):
                db.add(UserModel(user_id=identities[index], email=f"{identities[index]}@example.test",
                    hashed_password="unused-test-hash", full_name="N" * 128 if index == 0 else "Same Name",
                    role=role, is_active=index < 3))
            db.commit()
        assert client.get("/api/v1/operators").status_code in (401, 403)
        assert client.get("/api/v1/operators", headers={"X-API-Key": "wrong"}).status_code in (401, 403)
        result = client.get("/api/v1/operators", headers={"X-API-Key": settings.API_KEY})
        assert result.status_code == 200
        rows = {r["user_id"]: r for r in result.json()}
        for identity in identities[:3]:
            assert set(rows[str(identity)]) == {"user_id", "full_name", "role"}
        assert str(identities[3]) not in rows
        assert len(rows[str(identities[0])]["full_name"]) == 128
    finally:
        with SessionLocal() as db:
            db.query(UserModel).filter(UserModel.user_id.in_(identities)).delete(synchronize_session=False)
            db.commit()


def test_registered_operator_offline_history_and_batch_audit_preserve_snapshot(edge_batch):
    from uuid import uuid4
    from app.core.database import SessionLocal
    from app.models.user import UserModel, UserRole
    from app.models.audit import AuditLogModel
    from app.models.session import CandlingSessionModel
    identity, session_id = uuid4(), str(uuid4())
    payload, headers = edge_batch
    original_name = "Operator " + "N" * 119
    try:
        with SessionLocal() as db:
            db.add(UserModel(user_id=identity, email=f"{identity}@example.test", hashed_password="unused-test-hash",
                             full_name="Renamed operator", role=UserRole.OPERATOR, is_active=False))
            db.commit()
        assert client.post("/api/v1/batches/register", headers=headers,
            json={**payload, "operator_id": str(identity), "operator_name": original_name}).status_code == 200
        session = {"session_id": session_id, "batch_id": payload["batch_id"], "device_id": payload["device_id"],
            "stage": "DAY_10", "operator_name": original_name, "operator_id": str(identity),
            "started_at": "2026-10-29T00:00:00Z"}
        for _ in range(2):
            response = client.post("/api/v1/sessions", headers=headers, json=session)
            assert response.status_code == 200
            assert response.json()["operator_id"] == str(identity)
            assert response.json()["operator_name"] == original_name
        with SessionLocal() as db:
            audit = db.query(AuditLogModel).filter_by(entity_id=payload["batch_id"], action="BATCH_CREATED").one()
            assert audit.details["operator_id"] == str(identity)
        assert client.get(f"/api/v1/sessions/{session_id}", headers=headers).json()["operator_name"] == original_name
    finally:
        with SessionLocal() as db:
            db.query(CandlingSessionModel).filter_by(session_id=session_id).delete()
            db.query(UserModel).filter_by(user_id=identity).delete()
            db.commit()


@pytest.mark.parametrize("end,count,seconds,rate", [
    ("2026-10-29T08:10:00+08:00", 120, 600, 12),
    ("2026-10-29T00:00:00.500+00:00", 1, .5, 120),
    ("2026-10-29T00:00:00+00:00", 1, 0, None),
    ("2026-10-29T00:10:00+00:00", 0, 600, 0),
    (None, 120, None, None), ("bad", 120, None, None),
    ("2026-10-28T23:59:00+00:00", 120, None, None),
    ("2026-10-29T00:10:00", 120, None, None),
])
def test_session_metric_boundaries(end, count, seconds, rate):
    from app.core.session_metrics import session_metrics
    assert session_metrics("2026-10-29T00:00:00+00:00", end, count) == {
        "duration_seconds": seconds, "eggs_per_minute": rate}


def test_session_throughput_survives_duplicate_upload_and_completion(image_scan):
    from datetime import datetime, timedelta
    from uuid import uuid4

    _, headers, _, payload = image_scan
    scan = payload["scans"][0]
    session_id = scan["session_id"]
    url = f"/api/v1/sessions/{session_id}"
    assert client.get(url, headers=headers).json()["duration_seconds"] is None
    more = [{**scan, "scan_id": str(uuid4()), "sequence_number": index + 2} for index in range(119)]
    for _ in range(2):
        assert client.post("/api/v1/scans/sync", headers=headers, json={"scans": more}).status_code == 200
    start = datetime.fromisoformat(client.get(url, headers=headers).json()["started_at"])
    for _ in range(2):
        response = client.put(url + "/end", headers=headers, json={"ended_at": (start + timedelta(seconds=600)).isoformat()})
        assert response.status_code == 200
        assert response.json()["total_scanned"] == 120
        assert response.json()["duration_seconds"] == 600
        assert response.json()["eggs_per_minute"] == 12
    listed = client.get("/api/v1/sessions", params={"batch_id": scan["batch_id"], "limit": 200}, headers=headers).json()
    assert next(item for item in listed if item["session_id"] == session_id)["eggs_per_minute"] == 12
    analytics = client.get(f"/api/v1/batches/{scan['batch_id']}/analytics", headers=headers).json()
    expected_total = sum(item["duration_seconds"] for item in analytics["sessions"] if item["duration_seconds"] is not None)
    assert analytics["total_scan_duration_seconds"] == expected_total
    batches = client.get("/api/v1/batches", headers=headers).json()
    assert next(item for item in batches if item["batch_id"] == scan["batch_id"])["total_scan_duration_seconds"] == expected_total
    summary = next(item for item in analytics["sessions"] if item["session_id"] == session_id)
    assert summary["duration_seconds"] == 600 and summary["eggs_per_minute"] == 12
    for invalid in ((start - timedelta(seconds=1)).isoformat(), start.replace(tzinfo=None).isoformat()):
        rejected = client.put(url + "/end", headers=headers, json={"ended_at": invalid})
        assert rejected.status_code == 422 and rejected.json()["error"] == "INVALID_SESSION_END"
        assert client.get(url, headers=headers).json()["duration_seconds"] == 600


@pytest.fixture
def image_scan(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    session_id, scan_id = str(uuid4()), str(uuid4())
    headers = {"X-API-Key": settings.API_KEY}
    storage = tmp_path / "server_photos"
    storage.mkdir()
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage))
    # Exercise the actual public storage mount against isolated test evidence.
    mount = next(route.app for route in app.routes if getattr(route, "path", None) == "/storage")
    monkeypatch.setattr(mount, "directory", str(storage))
    monkeypatch.setattr(mount, "all_directories", [str(storage)])
    payload = {"scans": [{"scan_id": scan_id, "session_id": session_id,
        "batch_id": "BATCH-2026-08-KAY-01", "sequence_number": 910,
        "final_class": "FERTILE", "confidence": .95, "inference_ms": 20,
        "routing_action": "ACCEPT", "scanned_at": datetime.now(timezone.utc).isoformat()}]}
    try:
        assert client.post("/api/v1/scans/sync", headers=headers, json=payload).status_code == 200
        yield scan_id, headers, storage, payload
    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.session_id == session_id).delete()
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete()
            db.commit()


def jpeg_bytes(color="red"):
    import io
    from PIL import Image
    stream = io.BytesIO()
    Image.new("RGB", (32, 24), color).save(stream, format="JPEG")
    return stream.getvalue()


@pytest.fixture
def edge_batch():
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel
    from app.models.audit import AuditLogModel
    payload = {"batch_id": str(uuid4()), "batch_code": f"EDGE-TEST-{uuid4()}", "breed": "KAYUMANGGI",
        "incubator_id": "TEST-INC-7", "initial_egg_count": 100, "set_date": "2026-01-01T00:00:00+08:00",
        "notes": None, "device_id": "STATION-01-RP5", "operator_name": "Worker Test"}
    try:
        yield payload, {"X-API-Key": settings.API_KEY}
    finally:
        with SessionLocal() as db:
            ids = [b.batch_id for b in db.query(BatchModel).filter(BatchModel.batch_code == payload["batch_code"])]
            if ids:
                db.query(EggScanModel).filter(EggScanModel.batch_id.in_(ids)).delete(synchronize_session=False)
                db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id.in_(ids)).delete(synchronize_session=False)
                db.query(AuditLogModel).filter(AuditLogModel.entity_id.in_(ids)).delete(synchronize_session=False)
                db.query(BatchModel).filter(BatchModel.batch_id.in_(ids)).delete(synchronize_session=False)
            db.commit()


def test_edge_batch_registration_auth_idempotency_and_audit(edge_batch):
    from datetime import datetime
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    payload, headers = edge_batch
    assert client.post("/api/v1/batches/register", json=payload).status_code == 401
    assert client.post("/api/v1/batches/register", headers={"X-API-Key": "wrong"}, json=payload).status_code == 401
    for _ in range(2):
        response = client.post("/api/v1/batches/register", headers=headers, json=payload)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["batch_id"] == payload["batch_id"] and body["initial_egg_count"] == 100
        assert datetime.fromisoformat(body["set_date"]) == datetime.fromisoformat(payload["set_date"])
        assert body["created_by"] is None  # An entered operator name is not an authenticated user account.
    with SessionLocal() as db:
        audit = db.query(AuditLogModel).filter(AuditLogModel.entity_id == payload["batch_id"]).all()
        assert len(audit) == 1 and audit[0].details["operator_name"] == "Worker Test"
        assert audit[0].details["device_id"] == payload["device_id"]


@pytest.mark.parametrize("field,value", [("initial_egg_count", 99), ("incubator_id", "OTHER"),
    ("breed", "ITIM"), ("set_date", "2026-01-02T00:00:00+08:00"), ("batch_code", "OTHER-CODE")])
def test_edge_batch_conflicts_never_overwrite_saved_inventory(edge_batch, field, value):
    payload, headers = edge_batch
    assert client.post("/api/v1/batches/register", headers=headers, json=payload).status_code == 200
    rejected = client.post("/api/v1/batches/register", headers=headers, json={**payload, field: value})
    assert rejected.status_code == 409
    assert client.get(f"/api/v1/batches/{payload['batch_id']}", headers=headers).json()["initial_egg_count"] == 100


def test_edge_batch_duplicate_code_and_concurrent_replay_create_one_record(edge_batch):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4
    payload, headers = edge_batch
    def send(_):
        return client.post("/api/v1/batches/register", headers=headers, json=payload)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert client.post("/api/v1/batches/register", headers=headers,
        json={**payload, "batch_id": str(uuid4())}).status_code == 409


@pytest.mark.parametrize("field,value", [("initial_egg_count", True), ("incubator_id", " "),
    ("set_date", "2026-01-01T00:00:00"), ("set_date", "2999-01-01T00:00:00+08:00"), ("breed", "PEKIN")])
def test_edge_batch_requires_real_valid_incubation_details(edge_batch, field, value):
    payload, headers = edge_batch
    assert client.post("/api/v1/batches/register", headers=headers, json={**payload, field: value}).status_code == 422


def test_worker_can_create_batch_but_cannot_edit_or_delete(edge_batch):
    from uuid import uuid4
    from app.core.database import SessionLocal
    from app.core.security import create_access_token
    from app.models.user import UserModel
    payload, _ = edge_batch
    user_id = uuid4()
    with SessionLocal() as db:
        db.add(UserModel(user_id=user_id, email=f"{user_id}@test.invalid", full_name="Worker Test",
                         hashed_password="unused-test-fixture", role="OPERATOR", is_active=True))
        db.commit()
    try:
        headers = {"Authorization": "Bearer " + create_access_token(user_id, "OPERATOR")}
        body = {key: payload[key] for key in ("batch_code", "breed", "incubator_id", "initial_egg_count", "set_date", "notes")}
        created = client.post("/api/v1/batches", headers=headers, json=body)
        assert created.status_code == 200, created.text
        batch_id = created.json()["batch_id"]
        assert created.json()["created_by"] == str(user_id)
        assert client.put(f"/api/v1/batches/{batch_id}", headers=headers, json={"incubator_id": "OTHER"}).status_code == 403
        assert client.delete(f"/api/v1/batches/{batch_id}", headers=headers).status_code == 403
        with SessionLocal() as db:
            user = db.get(UserModel, user_id)
            user.is_active = False
            db.commit()
        assert client.post("/api/v1/batches", headers=headers, json=body).status_code == 404
    finally:
        with SessionLocal() as db:
            db.delete(db.get(UserModel, user_id))
            db.commit()


def test_offline_batch_to_real_backend_replays_lost_ack_then_session_scan_and_end(edge_batch, tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    from uuid import uuid4
    import requests
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "edge"))
    from src.db.local_db import LocalDatabaseManager
    from src.sync.sync_worker import BackgroundSyncWorker
    payload, headers = edge_batch
    db = LocalDatabaseManager(str(tmp_path / "edge.db"))
    db.save_local_batch(payload, payload["device_id"], payload["operator_name"])
    session_id, scan_id = str(uuid4()), str(uuid4())
    db.create_session(session_id, payload["batch_id"], payload["device_id"], "DAY_10", payload["operator_name"])
    db.record_scan(scan_id, session_id, payload["batch_id"], 1, "FERTILE", .81, 8, "ACCEPT", [])
    db.complete_session(session_id)
    worker = BackgroundSyncWorker(db, api_key=headers["X-API-Key"])
    phase, calls = {"lose_ack": True}, []
    def post(url, **kwargs):
        path = url.replace(worker.api_base_url, "")
        calls.append(path)
        response = client.post(path, **kwargs)
        if path.endswith("/batches/register") and phase["lose_ack"]:
            phase["lose_ack"] = False
            raise requests.ConnectionError("Backend committed; reply lost")
        return response
    monkeypatch.setattr("src.sync.sync_worker.requests.post", post)
    monkeypatch.setattr("src.sync.sync_worker.requests.put", lambda url, **k: client.put(url.replace(worker.api_base_url, ""), **k))
    worker._perform_sync()
    assert db.get_pending_batch_count() == db.get_unsynced_count() == 1
    assert calls == ["/api/v1/batches/register"]
    restarted = BackgroundSyncWorker(LocalDatabaseManager(db.db_path), api_key=headers["X-API-Key"])
    restarted._perform_sync()
    assert db.get_pending_batch_count() == db.get_unsynced_count() == 0, restarted.last_error
    assert db.get_session_stats(session_id)["end_synced_at"]
    assert client.get(f"/api/v1/scans/{scan_id}", headers=headers).json()["batch_id"] == payload["batch_id"]


def test_scan_photo_upload_replay_detail_and_public_image(image_scan):
    import hashlib
    scan_id, headers, storage, payload = image_scan
    data = jpeg_bytes()
    for _ in range(2):  # Lost acknowledgement replay must preserve identical bytes.
        response = client.post("/api/v1/scans/upload-image", headers=headers,
            data={"scan_id": scan_id}, files={"file": ("ignored-name.jpg", data, "image/jpeg")})
        assert response.status_code == 200, response.text
        ack = response.json()
        assert ack["scan_id"] == scan_id and ack["sha256"] == hashlib.sha256(data).hexdigest()
        assert ack["size_bytes"] == len(data)
        assert (storage / f"{scan_id}.jpg").read_bytes() == data
    assert client.get(ack["image_url"]).content == data
    assert client.post("/api/v1/scans/sync", headers=headers, json=payload).json()["duplicates_ignored"] == 1
    detail = client.get(f"/api/v1/scans/{scan_id}", headers=headers).json()
    assert detail["image_url"] == detail["thumbnail_url"] == ack["image_url"]
    items = client.get("/api/v1/scans/search", params={"q": scan_id}, headers=headers).json()["items"]
    assert len(items) == 1 and items[0]["image_url"] == ack["image_url"]


def test_scan_photo_invalid_unknown_and_unauthenticated_uploads(image_scan):
    from uuid import uuid4
    scan_id, headers, storage, _ = image_scan
    url = "/api/v1/scans/upload-image"
    assert client.post(url, data={"scan_id": scan_id}, files={"file": ("x.jpg", jpeg_bytes())}).status_code == 401
    assert client.post(url, headers=headers, data={"scan_id": str(uuid4())},
        files={"file": ("x.jpg", jpeg_bytes())}).status_code == 404
    for data in (b"not a photograph", jpeg_bytes()[:120]):
        assert client.post(url, headers=headers, data={"scan_id": scan_id},
            files={"file": ("x.jpg", data, "image/jpeg")}).status_code == 422
    assert not list(storage.iterdir())
    assert client.get(f"/api/v1/scans/{scan_id}", headers=headers).json()["image_url"] is None


def test_scan_photo_size_limit_and_conflicting_retry_preserve_evidence(image_scan, monkeypatch):
    from app.core.config import settings
    scan_id, headers, storage, _ = image_scan
    data = jpeg_bytes()
    def upload(data):
        return client.post("/api/v1/scans/upload-image", headers=headers, data={"scan_id": scan_id},
            files={"file": ("photo.jpg", data, "image/jpeg")})
    monkeypatch.setattr(settings, "MAX_SCAN_IMAGE_BYTES", len(data) - 1)
    assert upload(data).status_code == 413 and not list(storage.iterdir())
    monkeypatch.setattr(settings, "MAX_SCAN_IMAGE_BYTES", 10 * 1024 * 1024)
    assert upload(data).status_code == 200
    assert upload(jpeg_bytes("blue")).status_code == 409
    assert (storage / f"{scan_id}.jpg").read_bytes() == data


def test_scan_photo_storage_failure_is_atomic_and_retryable(image_scan, monkeypatch):
    from app.services import scan_images
    scan_id, headers, storage, _ = image_scan
    data = jpeg_bytes()
    replace = scan_images.os.replace
    monkeypatch.setattr(scan_images.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk unavailable")))
    response = client.post("/api/v1/scans/upload-image", headers=headers, data={"scan_id": scan_id},
        files={"file": ("photo.jpg", data, "image/jpeg")})
    assert response.status_code == 503 and not list(storage.iterdir())
    assert client.get(f"/api/v1/scans/{scan_id}", headers=headers).json()["image_url"] is None
    monkeypatch.setattr(scan_images.os, "replace", replace)
    assert client.post("/api/v1/scans/upload-image", headers=headers, data={"scan_id": scan_id},
        files={"file": ("photo.jpg", data, "image/jpeg")}).status_code == 200


def test_saved_edge_photo_syncs_end_to_end_through_backend(image_scan, tmp_path, monkeypatch):
    """Actual SQLite outbox -> sync worker -> API -> PostgreSQL -> public JPEG."""
    from pathlib import Path
    import sys
    from app.core.config import settings
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "edge"))
    from src.db.local_db import LocalDatabaseManager
    from src.sync.sync_worker import BackgroundSyncWorker

    scan_id, headers, storage, payload = image_scan
    original = payload["scans"][0]
    local = LocalDatabaseManager(str(tmp_path / "edge" / "scans.db"))
    local.create_session(original["session_id"], original["batch_id"], "STATION-01-RP5", "DAY_10", "Test")
    # Use an existing Edge JPEG so the backend test needs no CV/camera packages.
    photo = tmp_path / "edge" / "local_scans" / f"{scan_id}.jpg"
    photo.parent.mkdir()
    photo.write_bytes(jpeg_bytes())
    local.record_scan(scan_id, original["session_id"], original["batch_id"], 910,
        "FERTILE", .95, 20, "ACCEPT", [], str(photo))
    worker = BackgroundSyncWorker(local, api_key=settings.API_KEY)
    worker._registered_sessions.add(original["session_id"])
    def post(url, **kwargs):
        kwargs.pop("timeout")
        return client.post(url.replace(worker.api_base_url, ""), **kwargs)
    monkeypatch.setattr("src.sync.sync_worker.requests.post", post)
    worker._perform_sync()
    assert local.get_unsynced_count() == 0 and worker.last_error is None
    detail = client.get(f"/api/v1/scans/{scan_id}", headers=headers).json()
    assert client.get(detail["image_url"]).content == Path(photo).read_bytes()
    assert (storage / f"{scan_id}.jpg").is_file()


def test_edge_heartbeat_authentication_and_persistence():
    from uuid import uuid4
    from datetime import datetime
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.device import DeviceModel

    device_id = f"TEST-{uuid4()}"
    headers = {"X-API-Key": settings.API_KEY}
    url = f"/api/v1/devices/{device_id}/heartbeat"
    assert client.post(url, json={"status": "ONLINE"}).status_code == 401
    assert client.post(url, json={"status": "ONLINE"}, headers=headers).status_code == 404
    try:
        registered = client.post('/api/v1/devices/register', headers=headers, json={
            'device_id': device_id, 'device_name': 'Heartbeat integration test', 'servo_pulse_ms': 321,
        })
        assert registered.status_code == 200
        for state in ('ONLINE', 'SCANNING'):
            result = client.post(url, headers=headers, json={'status': state})
            assert result.status_code == 200
            data = result.json()
            assert data['status'] == state
            assert data['servo_pulse_ms'] == 321
            assert datetime.fromisoformat(data['last_heartbeat']).tzinfo is not None
        with SessionLocal() as db:
            saved = db.get(DeviceModel, device_id)
            assert saved.status.value == 'SCANNING'
            assert saved.last_heartbeat is not None
    finally:
        with SessionLocal() as db:
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete()
            db.commit()


def test_scan_history_pagination_search_and_confidence_bands():
    from app.core.config import settings
    headers = {"X-API-Key": settings.API_KEY}
    first = client.get("/api/v1/scans/search", params={"limit": 2, "sort": "scanned_at", "order": "asc"}, headers=headers)
    assert first.status_code == 200
    page = first.json()
    assert page["total"] > 100  # The seeded history must remain reachable beyond the old UI cap.
    assert len(page["items"]) == 2
    second = client.get("/api/v1/scans/search", params={"limit": 2, "offset": 2, "sort": "scanned_at", "order": "asc"}, headers=headers).json()
    assert second["total"] == page["total"]
    assert not ({item["scan_id"] for item in page["items"]} & {item["scan_id"] for item in second["items"]})
    older = client.get("/api/v1/scans/search", params={"limit": 2, "offset": 100}, headers=headers).json()
    assert older["items"]
    totals = []
    for band, lower, upper in [("LOW", 0, .75), ("MID", .75, .90), ("HIGH", .90, 1.01)]:
        response = client.get("/api/v1/scans/search", params={"confidence": band, "limit": 200}, headers=headers)
        assert response.status_code == 200
        result = response.json()
        totals.append(result["total"])
        assert all(lower <= item["confidence"] < upper for item in result["items"])
    assert sum(totals) == page["total"]
    reviews = client.get("/api/v1/scans/search", params={"confidence": "REVIEW", "limit": 200}, headers=headers).json()
    assert all(item["routing_action"] == "MANUAL_REVIEW" or
               (item["confidence"] < .70 and not item["is_overridden"]) for item in reviews["items"])
    scan = page["items"][0]
    found = client.get("/api/v1/scans/search", params={"q": scan["scan_id"]}, headers=headers).json()
    assert found["total"] == 1
    assert found["items"][0]["scan_id"] == scan["scan_id"]
    batch = client.get("/api/v1/scans/search", params={"batch_id": scan["batch_id"], "final_class": scan["final_class"]}, headers=headers).json()
    assert all(item["batch_id"] == scan["batch_id"] and item["final_class"] == scan["final_class"] for item in batch["items"])
    assert client.get("/api/v1/scans/search", params={"q": "%"}, headers=headers).json()["total"] == 0
    assert client.get("/api/v1/scans/search", params={"sort": "unknown"}, headers=headers).status_code == 422
    assert client.get("/api/v1/scans/search", params={"offset": -1}, headers=headers).status_code == 422


def test_device_calibration_requires_authorization_and_persists():
    login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    device = client.get("/api/v1/devices", headers=headers).json()[0]
    url = f"/api/v1/devices/{device['device_id']}"
    original = {key: device[key] for key in ("conveyor_speed_cm_s", "conveyor_dist_cm", "servo_pulse_ms")}
    assert client.patch(url, json=original).status_code == 401
    invalid = {**original, "conveyor_speed_cm_s": 0}
    assert client.patch(url, json=invalid, headers=headers).status_code == 422
    changed = {**original, "servo_pulse_ms": original["servo_pulse_ms"] + 1}
    try:
        response = client.patch(url, json=changed, headers=headers)
        assert response.status_code == 200
        stored = next(item for item in client.get("/api/v1/devices", headers=headers).json() if item["device_id"] == device["device_id"])
        assert stored["servo_pulse_ms"] == changed["servo_pulse_ms"]
    finally:
        assert client.patch(url, json=original, headers=headers).status_code == 200


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


def test_login_and_me():
    # Login as seeded admin
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    assert login_resp.status_code == 200
    token_data = login_resp.json()
    assert "access_token" in token_data
    token = token_data["access_token"]

    # Access /me
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["email"] == "admin@ovalens.fu.edu.ph"
    assert me_data["role"] == "ADMIN"


def test_list_batches():
    from app.core.config import settings
    response = client.get("/api/v1/batches", headers={"X-API-Key": settings.API_KEY})
    assert response.status_code == 200
    batches = response.json()
    assert len(batches) >= 4


def test_analytics_overview():
    from app.core.config import settings
    response = client.get("/api/v1/analytics/overview", headers={"X-API-Key": settings.API_KEY})
    assert response.status_code == 200
    data = response.json()
    assert data["total_eggs_scanned"] >= 500
    assert data["total_fertile"] + data["total_infertile"] == data["total_eggs_scanned"]
    assert data["total_fertile"] >= 0
    assert data["total_infertile"] >= 0
    assert data["overall_fertility_rate"] > 0.0


def test_graph_counts_ignore_drifted_session_counters():
    from sqlalchemy import func
    from app.core.database import SessionLocal
    from app.models.session import CandlingSessionModel
    from app.models.scan import EggScanModel, FertilityClass
    from app.models.settings import HatcherySettingsModel
    from app.services.batch_service import BatchService
    from app.services.analytics_service import AnalyticsService

    with SessionLocal() as db:
        session = db.query(CandlingSessionModel).filter(CandlingSessionModel.total_scanned > 0).first()
        batch_id = session.batch_id
        actual = db.query(func.count(EggScanModel.scan_id)).filter(EggScanModel.batch_id == batch_id).scalar()
        infertile = db.query(func.count(EggScanModel.scan_id)).filter(EggScanModel.batch_id == batch_id, EggScanModel.final_class == FertilityClass.INFERTILE).scalar()
        # Deliberately corrupt only this uncommitted counter cache; rollback on exit.
        session.total_scanned += 999
        session.infertile_count += 999
        db.flush()
        summary = BatchService.get_batch_summary(db, batch_id)
        detailed = BatchService.get_batch_deep_analytics(db, batch_id)
        economics = AnalyticsService.get_economic_yield(db, batch_id=batch_id)
        assert summary.total_scanned == actual
        assert summary.fertile_count + summary.infertile_count == actual
        assert detailed.total_scanned_day_10 == actual
        assert sum(item.total_scanned for item in detailed.sessions) == actual
        assert detailed.infertile_penoy_day_10 == infertile
        assert economics.penoy_culled_day_10 == infertile
        price = float(db.query(HatcherySettingsModel).first().penoy_unit_price_php)
        assert economics.estimated_penoy_salvage_value_php == round(infertile * price, 2)
        assert AnalyticsService.get_economic_yield(db, batch_id='TEST-NONEXISTENT').total_economic_benefit_php == 0
        db.rollback()


def test_analytics_scopes_and_chart_totals_reconcile():
    from app.core.config import settings
    headers = {"X-API-Key": settings.API_KEY}
    batches = client.get('/api/v1/batches', params={'limit': 200}, headers=headers).json()
    overview = client.get('/api/v1/analytics/overview', headers=headers).json()
    assert sum(batch['total_scanned'] for batch in batches) == overview['total_eggs_scanned']
    assert sum(batch['fertile_count'] for batch in batches) == overview['total_fertile']
    assert sum(batch['infertile_count'] for batch in batches) == overview['total_infertile']
    for breed in ('KAYUMANGGI', 'ITIM', 'KHAKI'):
        for status in ('INCUBATING', 'CANDLING_DUE', 'COMPLETED'):
            selected = [batch for batch in batches if batch['breed'] == breed and batch['status'] == status]
            response = client.get('/api/v1/analytics/economic-yield', params={'breed': breed, 'status': status}, headers=headers)
            assert response.status_code == 200
            economics = response.json()
            expected = sum(batch['infertile_count'] for batch in selected)
            assert economics['penoy_culled_day_10'] == expected
            assert economics['estimated_penoy_salvage_value_php'] == round(expected * economics['penoy_unit_price_php'], 2)
    assert client.get('/api/v1/analytics/economic-yield', params={'status': 'INVALID'}, headers=headers).status_code == 422


def test_forecast_with_scans_and_zero_fertile_never_uses_breed_baseline():
    from app.core.database import SessionLocal
    from app.models.scan import EggScanModel, FertilityClass
    from app.services.forecast_service import ForecastService

    with SessionLocal() as db:
        batch_id = db.query(EggScanModel.batch_id).first()[0]
        db.query(EggScanModel).filter(EggScanModel.batch_id == batch_id).update({'final_class': FertilityClass.INFERTILE})
        prediction = ForecastService.get_batch_forecast(db, batch_id)
        assert prediction.detected_fertility_rate == 0
        assert prediction.predicted_hatched_count == 0
        db.rollback()


def test_analytics_economic_yield():
    from app.core.config import settings
    response = client.get("/api/v1/analytics/economic-yield", headers={"X-API-Key": settings.API_KEY})
    assert response.status_code == 200
    data = response.json()
    assert "penoy_culled_day_10" in data
    assert data["total_economic_benefit_php"] > 0


def test_pdf_and_csv_reports():
    from datetime import datetime, timezone
    from uuid import uuid4

    login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    batch_code = f"BATCH-RPT-{uuid4().hex[:8].upper()}"

    created = client.post("/api/v1/batches", headers=headers, json={
        "batch_code": batch_code,
        "breed": "KAYUMANGGI",
        "incubator_id": "INC-RPT-1",
        "initial_egg_count": 20,
        "set_date": datetime.now(timezone.utc).isoformat(),
    })
    assert created.status_code == 200
    batch_id = created.json()["batch_id"]
    try:
        assert client.get(f"/api/v1/reports/batch/{batch_id}/csv").status_code == 401
        assert client.get(f"/api/v1/reports/batch/{batch_id}/pdf").status_code == 401

        # Test CSV
        csv_resp = client.get(f"/api/v1/reports/batch/{batch_id}/csv", headers=headers)
        assert csv_resp.status_code == 200
        assert "Scan ID,Batch ID" in csv_resp.text

        # Test PDF
        pdf_resp = client.get(f"/api/v1/reports/batch/{batch_id}/pdf", headers=headers)
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
    finally:
        client.delete(f"/api/v1/batches/{batch_id}", headers=headers)


def test_settings_endpoint():
    from app.core.config import settings
    # Get settings
    resp = client.get("/api/v1/settings", headers={"X-API-Key": settings.API_KEY})
    assert resp.status_code == 200
    data = resp.json()
    assert data["penoy_unit_price_php"] == 14.00
    assert data["duckling_unit_price_php"] == 40.00


def test_mortality_progression():
    from app.core.config import settings
    resp = client.get("/api/v1/analytics/mortality-progression", headers={"X-API-Key": settings.API_KEY})
    assert resp.status_code == 200
    data = resp.json()
    assert data["day_10_outcome"]["day_marker"] == 10
    assert len(data["breed_breakdown"]) >= 3


def test_strict_day_10_two_class_contract():
    from pydantic import ValidationError
    from app.models.batch import BatchStage
    from app.models.scan import FertilityClass
    from app.models.session import CandlingStage
    from app.schemas.session import SessionCreate
    from datetime import datetime, timezone
    from uuid import uuid4

    assert {item.value for item in FertilityClass} == {"FERTILE", "INFERTILE"}
    assert {item.value for item in CandlingStage} == {"DAY_10"}
    assert "DAY_18" not in {item.value for item in BatchStage}
    assert "DAY_25" not in {item.value for item in BatchStage}

    with pytest.raises(ValidationError):
        SessionCreate(
            session_id=uuid4(), batch_id="BATCH-01", device_id="STATION-1",
            stage="DAY_18", operator_name="Tester", started_at=datetime.now(timezone.utc)
        )


def test_batch_analytics_and_milestones():
    from app.core.config import settings
    headers = {"X-API-Key": settings.API_KEY}
    # Check milestones
    ms_resp = client.post("/api/v1/batches/check-milestones", headers=headers)
    assert ms_resp.status_code == 200
    ms_data = ms_resp.json()
    assert "evaluated_batches" in ms_data

    # Batch Analytics
    an_resp = client.get("/api/v1/batches/BATCH-2026-08-KAY-01/analytics", headers=headers)
    assert an_resp.status_code == 200
    an_data = an_resp.json()
    assert an_data["batch_id"] == "BATCH-2026-08-KAY-01"
    assert "day_10_fertility_rate" in an_data
    assert "penoy_salvage_value_php" in an_data


def test_human_in_the_loop_override_audit_logging():
    # 1. Login to get token
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. Fetch scans
    scans_resp = client.get("/api/v1/scans?limit=5", headers=auth_headers)
    assert scans_resp.status_code == 200
    scans = scans_resp.json()
    assert len(scans) > 0
    target_scan = scans[0]
    scan_id = target_scan["scan_id"]

    # 3. Perform Human-in-the-loop override
    new_class = "INFERTILE" if target_scan["final_class"] == "FERTILE" else "FERTILE"
    override_resp = client.patch(
        f"/api/v1/scans/{scan_id}/override",
        json={"final_class": new_class, "reason": "Operator visual review confirmed embryo vein status"},
        headers=auth_headers
    )
    assert override_resp.status_code == 200
    updated_scan = override_resp.json()
    assert updated_scan["final_class"] == new_class
    assert updated_scan["routing_action"] == ("ACCEPT" if new_class == "FERTILE" else "REJECT")

    # 4. Verify audit log was recorded
    audit_resp = client.get("/api/v1/audit-logs?action=MANUAL_CLASSIFICATION_OVERRIDE", headers=auth_headers)
    assert audit_resp.status_code == 200
    audit_logs = audit_resp.json()
    assert len(audit_logs) > 0
    matching_log = next((l for l in audit_logs if l["entity_id"] == str(scan_id)), None)
    assert matching_log is not None
    assert matching_log["action"] == "MANUAL_CLASSIFICATION_OVERRIDE"
    assert matching_log["details"]["new_class"] == new_class
    assert "reason" in matching_log["details"]


def test_rbac_and_admin_security_protections():
    # 1. Login as admin
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    assert admin_login.status_code == 200
    admin_data = admin_login.json()
    admin_token = admin_data["access_token"]
    admin_id = admin_data["user"]["user_id"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 2. Verify admin can list users
    users_resp = client.get("/api/v1/users", headers=admin_headers)
    assert users_resp.status_code == 200
    assert len(users_resp.json()) >= 1

    # 3. Verify self-deactivation guard on admin account
    self_toggle = client.patch(f"/api/v1/users/{admin_id}/status", headers=admin_headers)
    assert self_toggle.status_code == 400
    assert "Cannot suspend your own" in self_toggle.json()["detail"]

    # 4. Verify unauthenticated override is rejected
    unauth_override = client.patch(
        "/api/v1/scans/00000000-0000-0000-0000-000000000000/override",
        json={"final_class": "INFERTILE", "reason": "Testing unauth"}
    )
    assert unauth_override.status_code == 401


def test_hatch_yield_forecast_and_backup_service():
    # 1. Login as admin
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 2. Test Day 28 Biological Forecast Endpoint
    forecast_resp = client.get("/api/v1/batches/BATCH-2026-08-KAY-01/forecast", headers=admin_headers)
    assert forecast_resp.status_code == 200
    forecast_data = forecast_resp.json()
    assert forecast_data["batch_id"] == "BATCH-2026-08-KAY-01"
    assert "predicted_hatched_count" in forecast_data
    assert "predicted_hatchability_rate" in forecast_data
    assert "projected_total_revenue_php" in forecast_data
    assert forecast_data["anomaly_status"] in ("OPTIMAL", "WARNING", "CRITICAL")
    assert len(forecast_data["advisory_notes"]) >= 1

    # 3. Test Database Backup Creation
    backup_create = client.post("/api/v1/settings/backups/create", headers=admin_headers)
    assert backup_create.status_code == 200
    backup_res = backup_create.json()
    assert backup_res["status"] == "success"
    assert backup_res["filename"].endswith(".json.gz")
    assert backup_res["file_size_kb"] > 0

    # 4. Test List Backups
    backups_list = client.get("/api/v1/settings/backups", headers=admin_headers)
    assert backups_list.status_code == 200
    assert len(backups_list.json()) >= 1
    backup_file = backups_list.json()[0]["filename"]

    # 5. Test Download Backup Endpoint
    download_resp = client.get(f"/api/v1/settings/backups/{backup_file}/download", headers=admin_headers)
    assert download_resp.status_code == 200
    assert download_resp.headers["content-type"] == "application/gzip"


def test_user_profile_and_password_change_flow():
    # 1. Login as admin and create dedicated test user
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    import time
    test_email = f"tester_{int(time.time())}@ovalens.fu.edu.ph"
    create_res = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": test_email,
            "password": "InitialPassword@123",
            "full_name": "Test Operator Proponent",
            "role": "OPERATOR"
        }
    )
    assert create_res.status_code == 200

    # 2. Login as the newly created user
    user_login = client.post(
        "/api/v1/auth/login",
        json={"email": test_email, "password": "InitialPassword@123"}
    )
    assert user_login.status_code == 200
    user_token = user_login.json()["access_token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # 3. Update profile name
    update_prof = client.patch(
        "/api/v1/users/me/profile",
        json={"full_name": "Maria Clara (Updated Lead)"},
        headers=user_headers
    )
    assert update_prof.status_code == 200
    assert update_prof.json()["full_name"] == "Maria Clara (Updated Lead)"

    # 4. Fail password change on wrong current password
    bad_pw = client.patch(
        "/api/v1/users/me/password",
        json={"current_password": "WrongPassword999", "new_password": "NewSecretPassword@456"},
        headers=user_headers
    )
    assert bad_pw.status_code == 400
    assert "Current password verification failed" in bad_pw.json()["detail"]

    # 5. Success password change
    good_pw = client.patch(
        "/api/v1/users/me/password",
        json={"current_password": "InitialPassword@123", "new_password": "NewOperatorPass@789"},
        headers=user_headers
    )
    assert good_pw.status_code == 200
    assert good_pw.json()["status"] == "success"

    # 6. Verify login with new password
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": test_email, "password": "NewOperatorPass@789"}
    )
    assert new_login.status_code == 200
    assert "access_token" in new_login.json()


def test_manual_review_routing_action_sync_and_metrics():
    from uuid import uuid4
    from datetime import datetime, timezone
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.scan import EggScanModel, RoutingAction
    from app.models.session import CandlingSessionModel

    headers = {"X-API-Key": settings.API_KEY}
    test_session_id = str(uuid4())
    scan_id_1 = str(uuid4())
    scan_id_2 = str(uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    # Ingest 2 scans: one normal ACCEPT, one low-confidence MANUAL_REVIEW
    payload = {
        "scans": [
            {
                "scan_id": scan_id_1,
                "session_id": test_session_id,
                "batch_id": "BATCH-2026-08-KAY-01",
                "sequence_number": 901,
                "final_class": "FERTILE",
                "confidence": 0.9450,
                "inference_ms": 28,
                "routing_action": "ACCEPT",
                "cradle_index": 1,
                "aspect_ratio": 0.78,
                "vascular_index": 0.812,
                "detections": [],
                "scanned_at": now_iso
            },
            {
                "scan_id": scan_id_2,
                "session_id": test_session_id,
                "batch_id": "BATCH-2026-08-KAY-01",
                "sequence_number": 902,
                "final_class": "FERTILE",
                "confidence": 0.7100,
                "inference_ms": 32,
                "routing_action": "MANUAL_REVIEW",
                "cradle_index": 2,
                "aspect_ratio": 0.81,
                "vascular_index": 0.450,
                "detections": [],
                "scanned_at": now_iso
            }
        ]
    }

    try:
        sync_resp = client.post("/api/v1/scans/sync", json=payload, headers=headers)
        assert sync_resp.status_code == 200
        sync_data = sync_resp.json()
        assert sync_data["status"] == "success"
        assert sync_data["synced_count"] == 2

        # Verify session rolled up manual_review_count
        with SessionLocal() as db:
            session_record = db.get(CandlingSessionModel, test_session_id)
            assert session_record is not None
            assert session_record.total_scanned == 2
            assert session_record.manual_review_count == 1
            assert session_record.fertile_count == 2

        # Verify individual scan attributes
        scan_detail = client.get(f"/api/v1/scans/{scan_id_2}", headers=headers).json()
        assert scan_detail["routing_action"] == "MANUAL_REVIEW"
        assert scan_detail["cradle_index"] == 2
        assert scan_detail["aspect_ratio"] == 0.81
        assert scan_detail["vascular_index"] == 0.45
        assert scan_detail["is_overridden"] is False

    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.session_id == test_session_id).delete()
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == test_session_id).delete()
            db.commit()


def test_seventy_percent_automatic_scans_sync_without_false_review_counts():
    from uuid import uuid4
    from datetime import datetime, timezone
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel
    from app.services.scan_metrics import scan_totals

    session_id = str(uuid4())
    cases = [("FERTILE", .70, "ACCEPT"), ("INFERTILE", .72, "REJECT"),
             ("FERTILE", .69, "MANUAL_REVIEW"), ("FERTILE", .95, "MANUAL_REVIEW")]
    scans = [{"scan_id": str(uuid4()), "session_id": session_id, "batch_id": "BATCH-2026-08-KAY-01",
              "sequence_number": 920 + index, "final_class": kind, "confidence": confidence,
              "inference_ms": 8, "routing_action": action, "scanned_at": datetime.now(timezone.utc).isoformat()}
             for index, (kind, confidence, action) in enumerate(cases)]
    try:
        for attempt in range(2):
            response = client.post("/api/v1/scans/sync", headers={"X-API-Key": settings.API_KEY}, json={"scans": scans})
            assert response.status_code == 200
            assert response.json()["synced_count"] == (4 if attempt == 0 else 0)
        with SessionLocal() as db:
            session = db.get(CandlingSessionModel, session_id)
            assert session.total_scanned == 4 and session.manual_review_count == 2
            totals = scan_totals(db, session_id=session_id)
            assert totals.scanned == 4 and totals.manual_review == 2
        for scan, (_, _, action) in zip(scans, cases):
            response = client.get("/api/v1/scans/search", params={"confidence": "REVIEW", "q": scan["scan_id"]}, headers={"X-API-Key": settings.API_KEY})
            assert response.status_code == 200
            assert response.json()["total"] == int(action == "MANUAL_REVIEW")
    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.session_id == session_id).delete()
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete()
            db.commit()


def test_edge_session_end_replay_preserves_time_counts_and_incubation_state(image_scan):
    from datetime import datetime, timedelta, timezone

    scan_id, headers, _, payload = image_scan
    session_id = payload["scans"][0]["session_id"]
    batch_id = payload["scans"][0]["batch_id"]
    before = client.get(f"/api/v1/batches/{batch_id}", headers=headers).json()
    ended_at = (datetime.fromisoformat(payload["scans"][0]["scanned_at"]) + timedelta(seconds=1)).astimezone(
        timezone(timedelta(hours=8))).isoformat()
    for _ in range(2):
        response = client.put(f"/api/v1/sessions/{session_id}/end", headers=headers, json={"ended_at": ended_at})
        assert response.status_code == 200
        body = response.json()
        assert datetime.fromisoformat(body["ended_at"]) == datetime.fromisoformat(ended_at)
        assert body["total_scanned"] == 1
    after = client.get(f"/api/v1/batches/{batch_id}", headers=headers).json()
    assert after["status"] == before["status"] and after["current_stage"] == before["current_stage"]


@pytest.mark.parametrize("stage,status,expected_stage", [
    ("SETTING", "INCUBATING", "SETTING"),
    ("DAY_10", "CANDLING_DUE", "DAY_10"),
    ("HATCHED", "INCUBATING", "HATCHED"),
    ("COMPLETED", "COMPLETED", "COMPLETED"),
    ("COMPLETED", "ARCHIVED", "COMPLETED"),
])
def test_offline_session_registration_never_regresses_incubation(stage, status, expected_stage):
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel
    from app.models.session import CandlingSessionModel

    batch_id, session_id = f"SYNC-TEST-{uuid4()}", str(uuid4())
    now = datetime.now(timezone.utc)
    headers = {"X-API-Key": settings.API_KEY}
    try:
        with SessionLocal() as db:
            db.add(BatchModel(batch_id=batch_id, batch_code=batch_id, breed="KAYUMANGGI",
                incubator_id="TEST", initial_egg_count=1, set_date=now,
                target_hatch_date=now + timedelta(days=28), current_stage=stage, status=status))
            db.commit()
        for _ in range(2):
            response = client.post("/api/v1/sessions", headers=headers, json={
                "session_id": session_id, "batch_id": batch_id, "device_id": "STATION-01-RP5",
                "operator_name": "Test", "stage": "DAY_10", "started_at": now.isoformat()})
            assert response.status_code == 200
            assert response.json()["session_id"] == session_id
        batch = client.get(f"/api/v1/batches/{batch_id}", headers=headers).json()
        assert batch["current_stage"] == expected_stage and batch["status"] == status
    finally:
        with SessionLocal() as db:
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete()
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete()
            db.commit()


def test_candling_partial_progress_notification_and_edge_confirmation():
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    tag = uuid4().hex[:8].upper()
    batch_id = f"BATCH-CANDLE-{tag}"
    session_id = str(uuid4())
    now = datetime.now(timezone.utc)
    api_headers = {"X-API-Key": settings.API_KEY}
    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    try:
        with SessionLocal() as db:
            db.add(BatchModel(
                batch_id=batch_id,
                batch_code=batch_id,
                breed=DuckBreed.ITIM,
                incubator_id="INC-CANDLE-1",
                initial_egg_count=80,
                set_date=now - timedelta(days=11),
                target_hatch_date=now + timedelta(days=17),
                current_stage=BatchStage.SETTING,
                status=BatchStatus.CANDLING_DUE,
            ))
            db.commit()

        # Before any scans: NOT_CANDLED and day10_due notification
        list_0 = {b["batch_id"]: b for b in client.get("/api/v1/batches", headers=admin_headers).json()}
        assert list_0[batch_id]["candling_status"] == "NOT_CANDLED"
        feed_0 = {item["notification_id"]: item for item in client.get("/api/v1/notifications", headers=admin_headers).json()["items"]}
        assert f"milestone:day10_due:{batch_id}" in feed_0

        # Start session & upload partial scans (10 of 80)
        start_res = client.post("/api/v1/sessions", headers=api_headers, json={
            "session_id": session_id,
            "batch_id": batch_id,
            "device_id": "STATION-01-RP5",
            "operator_name": "Edge Op",
            "stage": "DAY_10",
            "started_at": now.isoformat(),
        })
        assert start_res.status_code == 200

        scans = [{
            "scan_id": str(uuid4()),
            "session_id": session_id,
            "batch_id": batch_id,
            "sequence_number": i + 1,
            "final_class": "FERTILE",
            "confidence": 0.94,
            "inference_ms": 14,
            "routing_action": "ACCEPT",
            "image_url": None,
            "detections": [],
            "scanned_at": (now + timedelta(seconds=i + 1)).isoformat(),
        } for i in range(10)]
        sync_res = client.post("/api/v1/scans/sync", headers=api_headers, json={"scans": scans})
        assert sync_res.status_code == 200

        # End session WITHOUT confirming batch completion -> remains PARTIAL / SETTING
        partial_end = client.put(
            f"/api/v1/sessions/{session_id}/end",
            headers=api_headers,
            json={"ended_at": (now + timedelta(seconds=20)).isoformat(), "mark_batch_candled": False},
        )
        assert partial_end.status_code == 200

        list_1 = {b["batch_id"]: b for b in client.get("/api/v1/batches", headers=admin_headers).json()}
        summary_1 = list_1[batch_id]
        assert summary_1["current_stage"] == "SETTING"
        assert summary_1["status"] == "CANDLING_DUE"
        assert summary_1["total_scanned"] == 10
        assert summary_1["candling_status"] == "PARTIAL"

        active_batches = {b["batch_id"]: b for b in client.get("/api/v1/batches/active", headers=api_headers).json()}
        assert active_batches[batch_id]["total_scanned"] == 10

        feed_1 = {item["notification_id"]: item for item in client.get("/api/v1/notifications", headers=admin_headers).json()["items"]}
        assert f"milestone:day10_due:{batch_id}" not in feed_1
        assert f"milestone:day10_incomplete:{batch_id}" in feed_1
        assert "10 of 80 eggs scanned" in feed_1[f"milestone:day10_incomplete:{batch_id}"]["message"]

        # Confirm batch candling complete via Edge session end -> DAY_10, INCUBATING, COMPLETED
        confirm_end = client.put(
            f"/api/v1/sessions/{session_id}/end",
            headers=api_headers,
            json={"ended_at": (now + timedelta(seconds=30)).isoformat(), "mark_batch_candled": True},
        )
        assert confirm_end.status_code == 200

        list_2 = {b["batch_id"]: b for b in client.get("/api/v1/batches", headers=admin_headers).json()}
        summary_2 = list_2[batch_id]
        assert summary_2["current_stage"] == "DAY_10"
        assert summary_2["status"] == "INCUBATING"
        assert summary_2["candling_status"] == "COMPLETED"

        feed_2 = {item["notification_id"]: item for item in client.get("/api/v1/notifications", headers=admin_headers).json()["items"]}
        assert f"milestone:day10_due:{batch_id}" not in feed_2
        assert f"milestone:day10_incomplete:{batch_id}" not in feed_2
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id == batch_id).delete()
            db.query(EggScanModel).filter(EggScanModel.batch_id == batch_id).delete()
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete()
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete()
            db.commit()


def test_scan_override_persists_is_overridden_and_reason():
    from uuid import uuid4
    from datetime import datetime, timezone
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    # 1. Login to get token
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"}
    )
    auth_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    api_headers = {"X-API-Key": settings.API_KEY}

    test_session_id = str(uuid4())
    scan_id = str(uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        # Ingest test scan
        client.post("/api/v1/scans/sync", headers=api_headers, json={
            "scans": [{
                "scan_id": scan_id,
                "session_id": test_session_id,
                "batch_id": "BATCH-2026-08-KAY-01",
                "sequence_number": 999,
                "final_class": "INFERTILE",
                "confidence": 0.8200,
                "inference_ms": 25,
                "routing_action": "REJECT",
                "scanned_at": now_iso
            }]
        })

        # Override scan
        override_resp = client.patch(
            f"/api/v1/scans/{scan_id}/override",
            headers=auth_headers,
            json={"final_class": "FERTILE", "reason": "Operator confirmed viable spider veins"}
        )
        assert override_resp.status_code == 200
        data = override_resp.json()
        assert data["final_class"] == "FERTILE"
        assert data["routing_action"] == "ACCEPT"
        assert data["is_overridden"] is True
        assert data["override_reason"] == "Operator confirmed viable spider veins"
        assert data["overridden_at"] is not None

        # Verify get_scan returns is_overridden
        detail_resp = client.get(f"/api/v1/scans/{scan_id}", headers=auth_headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["is_overridden"] is True
        assert detail["override_reason"] == "Operator confirmed viable spider veins"

    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.scan_id == scan_id).delete()
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == test_session_id).delete()
            db.commit()


def test_real_edge_device_telemetry_and_live_probe():
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.device import DeviceModel

    device_id = f"TEST-EDGE-{uuid4()}"
    headers = {"X-API-Key": settings.API_KEY}
    login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    auth_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    sample_telemetry = {
        "hostname": "OvaLens-Rig-01",
        "ip_address": "192.168.1.50",
        "camera": {"index": 0, "identity": "USB Camera DirectShow", "resolution": "1280x720", "fps": 30, "is_mock": False},
        "ai_model": {"engine_type": "ONNX Runtime FP16", "model_version": "best_v3.onnx", "sort_confidence": 0.70},
        "iot_rig": {"rig_profile": "unified_v4", "conveyor_port": "COM5", "servo_port": "COM7", "light_port": "COM9"},
        "storage": {"unsynced_scans": 0, "mode": "SQLite WAL"},
    }

    try:
        reg = client.post("/api/v1/devices/register", headers=headers, json={
            "device_id": device_id,
            "device_name": "Real Edge Station Rig",
            "hardware_platform": "Windows 11 AMD64",
            "model_version": "best_v3.onnx",
            "ip_address": "192.168.1.50",
            "edge_url": "http://192.168.1.50:8008",
            "telemetry": sample_telemetry,
        })
        assert reg.status_code == 200
        assert reg.json()["telemetry"]["hostname"] == "OvaLens-Rig-01"

        # Update heartbeat with live status and updated telemetry
        updated_telemetry = {**sample_telemetry, "storage": {"unsynced_scans": 2, "mode": "SQLite WAL"}}
        hb = client.post(f"/api/v1/devices/{device_id}/heartbeat", headers=headers, json={
            "status": "SCANNING",
            "ip_address": "192.168.1.50",
            "edge_url": "http://192.168.1.50:8008",
            "telemetry": updated_telemetry,
        })
        assert hb.status_code == 200
        assert hb.json()["status"] == "SCANNING"
        assert hb.json()["telemetry"]["storage"]["unsynced_scans"] == 2

        # Check authenticated GET /api/v1/devices/{device_id}
        dev = client.get(f"/api/v1/devices/{device_id}", headers=auth_headers)
        assert dev.status_code == 200
        assert dev.json()["telemetry"]["iot_rig"]["rig_profile"] == "unified_v4"

        # Check GET /api/v1/devices/{device_id}/live
        live = client.get(f"/api/v1/devices/{device_id}/live", headers=auth_headers)
        assert live.status_code == 200
        assert live.json()["device_id"] == device_id
        assert live.json()["telemetry"]["hostname"] == "OvaLens-Rig-01"
    finally:
        with SessionLocal() as db:
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete()
            db.commit()


def test_admin_can_update_user_details_and_enforces_safeguards():
    from uuid import uuid4, UUID
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.user import UserModel

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_data = admin_login.json()
    admin_id = admin_data["user"]["user_id"]
    admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

    mgr_login = client.post("/api/v1/auth/login", json={"email": "manager@ovalens.fu.edu.ph", "password": "Manager@123"})
    assert mgr_login.status_code == 200
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    tag = uuid4().hex[:8]
    initial_email = f"edit_target_{tag}@ovalens.fu.edu.ph"
    updated_email = f"edit_updated_{tag}@ovalens.fu.edu.ph"
    created_uid = None

    try:
        create_res = client.post(
            "/api/v1/users",
            headers=admin_headers,
            json={
                "email": initial_email,
                "password": "InitialPass@123",
                "full_name": "Original Sample Name",
                "role": "OPERATOR",
            },
        )
        assert create_res.status_code == 200
        created_uid = create_res.json()["user_id"]

        # 1. Non-admin (Manager) cannot edit users
        forbidden = client.patch(
            f"/api/v1/users/{created_uid}",
            headers=mgr_headers,
            json={"full_name": "Unauthorized Edit"},
        )
        assert forbidden.status_code == 403

        # 2. Admin cannot demote their own ADMIN role
        self_demote = client.patch(
            f"/api/v1/users/{admin_id}",
            headers=admin_headers,
            json={"role": "OPERATOR"},
        )
        assert self_demote.status_code == 400
        assert "own administrator role" in self_demote.json()["detail"]

        # 3. Duplicate email is rejected with 409
        dup = client.patch(
            f"/api/v1/users/{created_uid}",
            headers=admin_headers,
            json={"email": "manager@ovalens.fu.edu.ph"},
        )
        assert dup.status_code == 409

        # 4. Admin updates name, email, role, and resets password
        update_res = client.patch(
            f"/api/v1/users/{created_uid}",
            headers=admin_headers,
            json={
                "full_name": "Updated Lead Name",
                "email": updated_email,
                "role": "MANAGER",
                "password": "ResetPass@456",
            },
        )
        assert update_res.status_code == 200
        body = update_res.json()
        assert body["full_name"] == "Updated Lead Name"
        assert body["email"] == updated_email
        assert body["role"] == "MANAGER"

        # 5. Old password/email rejected; updated credentials work
        assert client.post("/api/v1/auth/login", json={"email": initial_email, "password": "InitialPass@123"}).status_code == 401
        login_new = client.post("/api/v1/auth/login", json={"email": updated_email, "password": "ResetPass@456"})
        assert login_new.status_code == 200
        assert login_new.json()["user"]["role"] == "MANAGER"
        assert login_new.json()["user"]["full_name"] == "Updated Lead Name"

        # 6. Unknown user returns 404
        missing = client.patch(
            f"/api/v1/users/{uuid4()}",
            headers=admin_headers,
            json={"full_name": "Nobody"},
        )
        assert missing.status_code == 404
    finally:
        with SessionLocal() as db:
            if created_uid:
                uid_obj = UUID(created_uid)
                db.query(AuditLogModel).filter(AuditLogModel.entity_id == created_uid).delete(synchronize_session=False)
                db.query(AuditLogModel).filter(AuditLogModel.user_id == uid_obj).delete(synchronize_session=False)
                db.query(UserModel).filter(UserModel.user_id == uid_obj).delete(synchronize_session=False)
            db.commit()


def test_notifications_derive_real_alerts_and_persist_per_user_read_state():
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.models.device import DeviceModel, DeviceStatus
    from app.models.notification import NotificationReadModel

    # Require JWT Bearer auth
    assert client.get("/api/v1/notifications").status_code == 401

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_id = admin_login.json()["user"]["user_id"]
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    mgr_login = client.post("/api/v1/auth/login", json={"email": "manager@ovalens.fu.edu.ph", "password": "Manager@123"})
    assert mgr_login.status_code == 200
    mgr_id = mgr_login.json()["user"]["user_id"]
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    tag = uuid4().hex[:8].upper()
    upcoming_id = f"BATCH-NOTIF-UP-{tag}"
    due_id = f"BATCH-NOTIF-DUE-{tag}"
    device_id = f"STATION-NOTIF-{tag}"
    now = datetime.now(timezone.utc)

    try:
        with SessionLocal() as db:
            db.add(BatchModel(
                batch_id=upcoming_id,
                batch_code=upcoming_id,
                breed=DuckBreed.KAYUMANGGI,
                incubator_id="INC-NOTIF-1",
                initial_egg_count=105,
                set_date=now - timedelta(days=5),
                target_hatch_date=now + timedelta(days=23),
                current_stage=BatchStage.SETTING,
                status=BatchStatus.INCUBATING,
            ))
            db.add(BatchModel(
                batch_id=due_id,
                batch_code=due_id,
                breed=DuckBreed.ITIM,
                incubator_id="INC-NOTIF-2",
                initial_egg_count=80,
                set_date=now - timedelta(days=11),
                target_hatch_date=now + timedelta(days=17),
                current_stage=BatchStage.SETTING,
                status=BatchStatus.CANDLING_DUE,
            ))
            db.add(DeviceModel(
                device_id=device_id,
                device_name=f"Sorter {tag}",
                status=DeviceStatus.ERROR,
                last_heartbeat=now,
            ))
            db.commit()

        feed = client.get("/api/v1/notifications", headers=admin_headers)
        assert feed.status_code == 200
        data = feed.json()
        by_id = {item["notification_id"]: item for item in data["items"]}

        upcoming_key = f"milestone:day10_upcoming:{upcoming_id}"
        due_key = f"milestone:day10_due:{due_id}"
        device_key = f"device:error:{device_id}"

        assert by_id[upcoming_key]["severity"] == "info"
        assert by_id[upcoming_key]["href"] == f"/batches?batch={upcoming_id}"
        assert by_id[upcoming_key]["is_read"] is False

        assert by_id[due_key]["severity"] == "warning"
        assert by_id[due_key]["is_read"] is False

        assert by_id[device_key]["severity"] == "error"
        assert by_id[device_key]["href"] == "/devices"

        # Marking one read persists for admin without affecting manager
        mark_one = client.post("/api/v1/notifications/read", headers=admin_headers, json={"notification_id": upcoming_key})
        assert mark_one.status_code == 200
        assert mark_one.json()["marked_count"] == 1

        # Idempotent replay
        replay = client.post("/api/v1/notifications/read", headers=admin_headers, json={"notification_id": upcoming_key})
        assert replay.status_code == 200
        assert replay.json()["marked_count"] == 0

        admin_after = {i["notification_id"]: i for i in client.get("/api/v1/notifications", headers=admin_headers).json()["items"]}
        mgr_after = {i["notification_id"]: i for i in client.get("/api/v1/notifications", headers=mgr_headers).json()["items"]}
        assert admin_after[upcoming_key]["is_read"] is True
        assert mgr_after[upcoming_key]["is_read"] is False

        # Mark all read for admin
        mark_all = client.post("/api/v1/notifications/read-all", headers=admin_headers)
        assert mark_all.status_code == 200
        admin_final = client.get("/api/v1/notifications", headers=admin_headers).json()
        assert admin_final["unread_count"] == 0
    finally:
        with SessionLocal() as db:
            db.query(NotificationReadModel).filter(
                NotificationReadModel.user_id.in_([admin_id, mgr_id]),
                NotificationReadModel.notification_key.in_([
                    f"milestone:day10_upcoming:{upcoming_id}",
                    f"milestone:day10_due:{due_id}",
                    f"device:error:{device_id}",
                ]),
            ).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id.in_([upcoming_id, due_id])).delete(synchronize_session=False)
            db.commit()


def test_staged_calibration_update_accept_and_decline():
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.device import DeviceModel

    device_id = f"CAL-TEST-{uuid4()}"
    edge_headers = {"X-API-Key": settings.API_KEY}
    login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    try:
        reg = client.post("/api/v1/devices/register", headers=edge_headers, json={
            "device_id": device_id,
            "device_name": "Calibration Sync Test Station",
        })
        assert reg.status_code == 200

        # 1. Admin stages a calibration update (including unified hardware fields)
        staged = client.patch(f"/api/v1/devices/{device_id}", headers=admin_headers, json={
            "conveyor_speed_cm_s": 14.0,
            "conveyor_dist_cm": 28.0,
            "servo_pulse_ms": 300,
            "edge_calibration": {"speed_us": 2800, "infertile_angle": 135, "sort_confidence": 0.75},
            "stage_for_edge": True,
        })
        assert staged.status_code == 200
        sync = staged.json()["calibration_sync"]
        assert sync["status"] == "PENDING"
        assert sync["revision"] == 1
        assert sync["requested"]["speed_us"] == 2800

        # 2. Heartbeat delivers pending calibration_sync to the edge station
        hb = client.post(f"/api/v1/devices/{device_id}/heartbeat", headers=edge_headers, json={"status": "ONLINE"})
        assert hb.status_code == 200
        assert hb.json()["calibration_sync"]["status"] == "PENDING"
        assert hb.json()["calibration_sync"]["revision"] == 1

        # 3. Edge operator declines rev 1 with a reason
        declined = client.post(f"/api/v1/devices/{device_id}/calibration-decision", headers=edge_headers, json={
            "revision": 1,
            "decision": "DECLINED",
            "operator_name": "Pedro Penduko",
            "reason": "Hardware belt tuned locally",
        })
        assert declined.status_code == 200
        assert declined.json()["calibration_sync"]["status"] == "DECLINED"
        assert declined.json()["calibration_sync"]["responded_by"] == "Pedro Penduko"
        assert declined.json()["calibration_sync"]["response_reason"] == "Hardware belt tuned locally"

        # 4. Admin stages rev 2, stale rev 1 decision is rejected with 409
        staged2 = client.patch(f"/api/v1/devices/{device_id}", headers=admin_headers, json={
            "conveyor_speed_cm_s": 15.0,
            "conveyor_dist_cm": 30.0,
            "servo_pulse_ms": 310,
            "edge_calibration": {"speed_us": 3000},
        })
        assert staged2.status_code == 200
        assert staged2.json()["calibration_sync"]["revision"] == 2
        stale = client.post(f"/api/v1/devices/{device_id}/calibration-decision", headers=edge_headers, json={
            "revision": 1,
            "decision": "ACCEPTED",
        })
        assert stale.status_code == 409

        # 5. Edge operator accepts rev 2
        accepted = client.post(f"/api/v1/devices/{device_id}/calibration-decision", headers=edge_headers, json={
            "revision": 2,
            "decision": "ACCEPTED",
            "operator_name": "Clarissa Lim",
            "applied_calibration": {"speed_us": 3000, "conveyor_speed_cm_s": 15.0},
        })
        assert accepted.status_code == 200
        assert accepted.json()["calibration_sync"]["status"] == "ACCEPTED"
        assert accepted.json()["calibration_sync"]["responded_by"] == "Clarissa Lim"

        # 6. Staging only hardware/sort fields omits legacy cm/s keys and rejects empty payload
        empty = client.patch(f"/api/v1/devices/{device_id}", headers=admin_headers, json={})
        assert empty.status_code == 422
        hw_only = client.patch(f"/api/v1/devices/{device_id}", headers=admin_headers, json={
            "edge_calibration": {"neutral_angle": 90, "speed_us": 2600},
            "stage_for_edge": True,
        })
        assert hw_only.status_code == 200
        hw_req = hw_only.json()["calibration_sync"]["requested"]
        assert hw_req == {"neutral_angle": 90, "speed_us": 2600}
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id == device_id).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.commit()


def test_database_integrity_and_multisession_sync_constraints():
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    api_headers = {"X-API-Key": settings.API_KEY}

    tag = uuid4().hex[:6].upper()
    code_a = f"BATCH DB {tag}"
    code_b = f"batch-db-{tag.lower()}"
    batch_id_main = f"BATCH-DB-{tag}"
    batch_id_empty = f"BATCH-EMPTY-{tag}"
    session_1 = str(uuid4())
    session_2 = str(uuid4())
    now = datetime.now(timezone.utc)

    try:
        # 1. Batch code case/delimiter collision returns 409 instead of 500
        create_a = client.post("/api/v1/batches", headers=admin_headers, json={
            "batch_code": code_a,
            "breed": "ITIM",
            "incubator_id": "INC-DB-1",
            "initial_egg_count": 50,
            "set_date": (now - timedelta(days=5)).isoformat(),
        })
        assert create_a.status_code == 200
        assert create_a.json()["batch_id"] == batch_id_main

        create_b = client.post("/api/v1/batches", headers=admin_headers, json={
            "batch_code": code_b,
            "breed": "ITIM",
            "incubator_id": "INC-DB-1",
            "initial_egg_count": 50,
            "set_date": (now - timedelta(days=5)).isoformat(),
        })
        assert create_b.status_code == 409

        # 2. Batch hatch counts validate lower & sum bounds (422)
        neg_upd = client.put(f"/api/v1/batches/{batch_id_main}", headers=admin_headers, json={"hatched_count": -1})
        assert neg_upd.status_code == 422
        sum_upd = client.put(f"/api/v1/batches/{batch_id_main}", headers=admin_headers, json={
            "hatched_count": 30,
            "unhatched_count": 25,
        })
        assert sum_upd.status_code == 422

        # 3. Multi-session scans/sync updates BOTH sessions & rejects session/batch mismatch
        for sid in (session_1, session_2):
            assert client.post("/api/v1/sessions", headers=api_headers, json={
                "session_id": sid,
                "batch_id": batch_id_main,
                "device_id": "STATION-01-RP5",
                "operator_name": "DB Tester",
                "stage": "DAY_10",
                "started_at": now.isoformat(),
            }).status_code == 200

        multi_sync = client.post("/api/v1/scans/sync", headers=api_headers, json={
            "scans": [
                {
                    "scan_id": str(uuid4()), "session_id": session_1, "batch_id": batch_id_main,
                    "sequence_number": 1, "final_class": "FERTILE", "confidence": 0.95,
                    "inference_ms": 12, "routing_action": "ACCEPT", "scanned_at": now.isoformat(),
                },
                {
                    "scan_id": str(uuid4()), "session_id": session_2, "batch_id": batch_id_main,
                    "sequence_number": 1, "final_class": "INFERTILE", "confidence": 0.90,
                    "inference_ms": 18, "routing_action": "REJECT", "scanned_at": now.isoformat(),
                },
            ]
        })
        assert multi_sync.status_code == 200
        assert client.get(f"/api/v1/sessions/{session_1}", headers=api_headers).json()["total_scanned"] == 1
        assert client.get(f"/api/v1/sessions/{session_2}", headers=api_headers).json()["total_scanned"] == 1

        mismatch = client.post("/api/v1/scans/sync", headers=api_headers, json={
            "scans": [{
                "scan_id": str(uuid4()), "session_id": session_1, "batch_id": batch_id_empty,
                "sequence_number": 2, "final_class": "FERTILE", "confidence": 0.90,
                "inference_ms": 10, "routing_action": "ACCEPT", "scanned_at": now.isoformat(),
            }]
        })
        assert mismatch.status_code == 422

        # Direct SQL/ORM insert violating composite FK (session_id, batch_id) is also rejected by Postgres
        from sqlalchemy.exc import IntegrityError
        with SessionLocal() as db:
            db.add(EggScanModel(
                scan_id=uuid4(),
                session_id=session_1,
                batch_id=batch_id_empty,
                sequence_number=9,
                final_class="FERTILE",
                confidence=0.95,
                inference_ms=10,
                routing_action="ACCEPT",
                scanned_at=now,
            ))
            try:
                db.commit()
                assert False, "Expected composite FK IntegrityError"
            except IntegrityError:
                db.rollback()

        # 4. Batch with recorded history cannot be hard-deleted; empty batch can be deleted
        assert client.delete(f"/api/v1/batches/{batch_id_main}", headers=admin_headers).status_code == 422
        assert client.post("/api/v1/batches", headers=admin_headers, json={
            "batch_code": batch_id_empty,
            "breed": "KHAKI",
            "incubator_id": "INC-DB-2",
            "initial_egg_count": 20,
            "set_date": (now - timedelta(days=2)).isoformat(),
        }).status_code == 200
        assert client.delete(f"/api/v1/batches/{batch_id_empty}", headers=admin_headers).status_code == 204
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id.in_([batch_id_main, batch_id_empty])).delete(synchronize_session=False)
            db.query(EggScanModel).filter(EggScanModel.batch_id == batch_id_main).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id == batch_id_main).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id.in_([batch_id_main, batch_id_empty])).delete(synchronize_session=False)
            db.commit()


def test_backup_snapshot_complete_and_transactional_restore():
    import gzip
    import json
    import os
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.services.backup_service import BACKUP_DIR

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    tag = uuid4().hex[:8].upper()
    batch_id = f"BATCH-BKP-{tag}"
    now = datetime.now(timezone.utc)
    backup_filename = None

    try:
        with SessionLocal() as db:
            db.add(BatchModel(
                batch_id=batch_id,
                batch_code=batch_id,
                breed=DuckBreed.KAYUMANGGI,
                incubator_id="INC-BKP",
                initial_egg_count=45,
                set_date=now - timedelta(days=6),
                target_hatch_date=now + timedelta(days=22),
                current_stage=BatchStage.SETTING,
                status=BatchStatus.INCUBATING,
                notes="Backup verify batch",
            ))
            db.commit()

        created = client.post("/api/v1/settings/backups/create", headers=admin_headers)
        assert created.status_code == 200
        backup_filename = created.json()["filename"]
        filepath = os.path.join(BACKUP_DIR, backup_filename)
        with gzip.open(filepath, "rt", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        assert snapshot["version"] == "2.1.0"
        assert "audit_logs" in snapshot["data"]
        assert "notification_reads" in snapshot["data"]
        assert any("hashed_password" in u for u in snapshot["data"]["users"])
        assert any(b["batch_id"] == batch_id and b["notes"] == "Backup verify batch" for b in snapshot["data"]["batches"])

        # Delete batch directly from DB, then restore from backup archive
        with SessionLocal() as db:
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete()
            db.commit()

        restored = client.post(f"/api/v1/settings/backups/{backup_filename}/restore", headers=admin_headers)
        assert restored.status_code == 200
        assert restored.json()["restored_counts"]["batches"] >= 1
        assert client.get(f"/api/v1/batches/{batch_id}", headers=admin_headers).status_code == 200

        # Active batch endpoint includes explicitly requested closed/cached IDs
        with SessionLocal() as db:
            row = db.get(BatchModel, batch_id)
            row.status = BatchStatus.COMPLETED
            row.current_stage = BatchStage.COMPLETED
            db.commit()
        active_with_id = client.get(f"/api/v1/batches/active?include_ids={batch_id}", headers=admin_headers).json()
        assert any(b["batch_id"] == batch_id and b["status"] == "COMPLETED" for b in active_with_id)
    finally:
        with SessionLocal() as db:
            if backup_filename:
                db.query(AuditLogModel).filter(AuditLogModel.entity_id == backup_filename).delete(synchronize_session=False)
                fp = os.path.join(BACKUP_DIR, backup_filename)
                if os.path.exists(fp):
                    os.remove(fp)
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete(synchronize_session=False)
            db.commit()


def test_device_name_rename_preserved_and_delete_guarded():
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.models.device import DeviceModel
    from app.models.session import CandlingSessionModel, CandlingStage
    from datetime import datetime, timedelta, timezone

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    edge_headers = {"X-API-Key": settings.API_KEY}

    tag = uuid4().hex[:8].upper()
    clean_dev_id = f"EDGE-CLEAN-{tag}"
    busy_dev_id = f"EDGE-BUSY-{tag}"
    batch_id = f"BATCH-DEV-{tag}"
    session_id = str(uuid4())
    now = datetime.now(timezone.utc)

    try:
        # Register clean & busy devices
        for did, name in [(clean_dev_id, "Original Clean Station"), (busy_dev_id, "Busy Station")]:
            res = client.post("/api/v1/devices/register", headers=edge_headers, json={
                "device_id": did,
                "device_name": name,
                "hardware_platform": "Jetson",
                "model_version": "yolov8n",
            })
            assert res.status_code == 200

        # Admin renames clean device; calibration_sync remains unchanged
        patch_res = client.patch(
            f"/api/v1/devices/{clean_dev_id}",
            headers=admin_headers,
            json={"device_name": "Renamed Sorter A", "stage_for_edge": False},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["device_name"] == "Renamed Sorter A"

        # Edge re-registers with its local default name -> server keeps custom DB name
        rereg = client.post("/api/v1/devices/register", headers=edge_headers, json={
            "device_id": clean_dev_id,
            "device_name": "Should Not Overwrite",
            "hardware_platform": "Jetson",
            "model_version": "yolov8n",
        })
        assert rereg.status_code == 200
        assert rereg.json()["device_name"] == "Renamed Sorter A"

        # Attach a batch + session to busy_dev_id -> delete must return 409
        with SessionLocal() as db:
            db.add(BatchModel(
                batch_id=batch_id,
                batch_code=batch_id,
                breed=DuckBreed.ITIM,
                incubator_id="INC-DEV",
                initial_egg_count=20,
                set_date=now - timedelta(days=10),
                target_hatch_date=now + timedelta(days=18),
                current_stage=BatchStage.DAY_10,
                status=BatchStatus.CANDLING_DUE,
            ))
            db.commit()
            db.add(CandlingSessionModel(
                session_id=session_id,
                batch_id=batch_id,
                device_id=busy_dev_id,
                stage=CandlingStage.DAY_10,
                operator_name="Test Op",
                started_at=now - timedelta(minutes=10),
            ))
            db.commit()

        assert client.delete(f"/api/v1/devices/{busy_dev_id}", headers=admin_headers).status_code == 409
        assert client.delete(f"/api/v1/devices/{clean_dev_id}", headers=admin_headers).status_code == 204
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id.in_([clean_dev_id, busy_dev_id])).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id.in_([clean_dev_id, busy_dev_id])).delete(synchronize_session=False)
            db.commit()


def test_batch_inventory_recheck_settings_thresholds_and_adapt_notifications():
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.models.device import DeviceModel
    from app.models.notification import OperationalAlertModel
    from app.models.scan import EggScanModel, FertilityClass, RoutingAction
    from app.models.session import CandlingSessionModel, CandlingStage

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    edge_headers = {"X-API-Key": settings.API_KEY}

    orig_settings = client.get("/api/v1/settings", headers=admin_headers).json()
    tag = uuid4().hex[:8].upper()
    batch_id = f"BATCH-INV-{tag}"
    overdue_batch_id = f"BATCH-DUE-{tag}"
    device_id = f"EDGE-INV-{tag}"
    session_id = uuid4()
    scan_ids = [uuid4(), uuid4(), uuid4()]
    created_alert_id = None
    now = datetime.now(timezone.utc)

    try:
        # 1. Verify settings alert thresholds round-trip
        upd = client.put("/api/v1/settings", headers=admin_headers, json={
            "device_offline_timeout_seconds": 120,
            "low_fertility_alert_threshold": 65.0,
            "high_review_rate_alert_threshold": 25.0,
            "overdue_grace_days": 1,
        })
        assert upd.status_code == 200
        body = upd.json()
        assert body["device_offline_timeout_seconds"] == 120
        assert body["low_fertility_alert_threshold"] == 65.0
        assert body["high_review_rate_alert_threshold"] == 25.0
        assert body["overdue_grace_days"] == 1

        # 2. Seed batch inventory + an overdue batch for ACCOUNTABILITY + unclosed shift > 4h
        with SessionLocal() as db:
            db.add(DeviceModel(device_id=device_id, device_name="Inventory Test Station"))
            db.add(BatchModel(
                batch_id=batch_id,
                batch_code=batch_id,
                breed=DuckBreed.KHAKI,
                incubator_id="INC-INV-1",
                initial_egg_count=100,
                set_date=now - timedelta(days=11),
                target_hatch_date=now + timedelta(days=17),
                current_stage=BatchStage.DAY_10,
                status=BatchStatus.CANDLING_DUE,
            ))
            db.add(BatchModel(
                batch_id=overdue_batch_id,
                batch_code=overdue_batch_id,
                breed=DuckBreed.ITIM,
                incubator_id="INC-INV-2",
                initial_egg_count=50,
                set_date=now - timedelta(days=13),
                target_hatch_date=now + timedelta(days=15),
                current_stage=BatchStage.SETTING,
                status=BatchStatus.CANDLING_DUE,
            ))
            db.commit()
            db.add(CandlingSessionModel(
                session_id=session_id,
                batch_id=batch_id,
                device_id=device_id,
                stage=CandlingStage.DAY_10,
                operator_name="Late Shift Op",
                started_at=now - timedelta(hours=5),
                ended_at=None,
                total_scanned=3,
                fertile_count=1,
                infertile_count=2,
                manual_review_count=1,
            ))
            db.commit()
            db.add_all([
                EggScanModel(
                    scan_id=scan_ids[0], session_id=session_id, batch_id=batch_id,
                    sequence_number=1, final_class=FertilityClass.FERTILE,
                    confidence=0.95, inference_ms=14, routing_action=RoutingAction.ACCEPT,
                    image_url="/uploads/s1.jpg", detections=[], scanned_at=now,
                ),
                EggScanModel(
                    scan_id=scan_ids[1], session_id=session_id, batch_id=batch_id,
                    sequence_number=2, final_class=FertilityClass.INFERTILE,
                    confidence=0.92, inference_ms=15, routing_action=RoutingAction.REJECT,
                    thumbnail_url="/uploads/s2_thumb.jpg", is_overridden=True, detections=[], scanned_at=now,
                ),
                EggScanModel(
                    scan_id=scan_ids[2], session_id=session_id, batch_id=batch_id,
                    sequence_number=3, final_class=FertilityClass.INFERTILE,
                    confidence=0.71, inference_ms=16, routing_action=RoutingAction.MANUAL_REVIEW,
                    detections=[], scanned_at=now,
                ),
            ])
            db.commit()

        # 3. Verify Inventory Reconciliation metrics
        inv = client.get(f"/api/v1/batches/{batch_id}/inventory", headers=admin_headers)
        assert inv.status_code == 200
        inv_json = inv.json()
        assert inv_json["total_scanned"] == 3
        assert inv_json["fertile_retained_count"] == 1
        assert inv_json["penoy_salvaged_count"] == 2
        assert inv_json["manual_review_count"] == 1
        assert inv_json["overridden_count"] == 1
        assert inv_json["photos_recorded_count"] == 2
        assert inv_json["proof_coverage_pct"] == pytest.approx(66.7, abs=0.1)
        assert inv_json["unscanned_or_variance"] == 97

        # 4. Verify Batch Recheck flag & resolution
        req_recheck = client.post(
            f"/api/v1/batches/{batch_id}/recheck",
            headers=admin_headers,
            json={"action": "REQUEST", "reason": "Verify borderline candling tray"},
        )
        assert req_recheck.status_code == 200
        assert req_recheck.json()["recheck_requested"] is True
        assert req_recheck.json()["recheck_reason"] == "Verify borderline candling tray"

        # 5. Create & inspect Adapt notification + verify expanded categories
        adapt_post = client.post("/api/v1/notifications/adapt", headers=edge_headers, json={
            "title": "Adapt chamber fan speed drift",
            "message": "Intake airflow below baseline during candling run.",
            "severity": "warning",
            "source": "ADAPT",
            "entity_id": batch_id,
            "href": "/devices",
        })
        assert adapt_post.status_code == 201
        created_alert_id = adapt_post.json()["alert_id"]
        adapt_list = client.get("/api/v1/notifications/adapt", headers=admin_headers)
        assert adapt_list.status_code == 200
        assert any(created_alert_id in a["notification_id"] for a in adapt_list.json()["items"])

        feed = client.get("/api/v1/notifications", headers=admin_headers)
        assert feed.status_code == 200
        categories = {item["category"] for item in feed.json()["items"]}
        assert {"DEFECT", "ACCOUNTABILITY", "ADAPT", "REVIEW"}.issubset(categories)

        # Resolve Adapt & Recheck
        assert client.post(f"/api/v1/notifications/adapt/{created_alert_id}/resolve", headers=admin_headers).status_code == 200
        res_recheck = client.post(f"/api/v1/batches/{batch_id}/recheck", headers=admin_headers, json={"action": "RESOLVE"})
        assert res_recheck.status_code == 200
        assert res_recheck.json()["recheck_requested"] is False
    finally:
        client.put("/api/v1/settings", headers=admin_headers, json={
            "device_offline_timeout_seconds": orig_settings.get("device_offline_timeout_seconds", 90),
            "low_fertility_alert_threshold": orig_settings.get("low_fertility_alert_threshold", 60.0),
            "high_review_rate_alert_threshold": orig_settings.get("high_review_rate_alert_threshold", 20.0),
            "overdue_grace_days": orig_settings.get("overdue_grace_days", 1),
        })
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id.in_([batch_id, overdue_batch_id])).delete(synchronize_session=False)
            if created_alert_id:
                db.query(OperationalAlertModel).filter(OperationalAlertModel.alert_id == created_alert_id).delete(synchronize_session=False)
            db.query(EggScanModel).filter(EggScanModel.scan_id.in_(scan_ids)).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id.in_([batch_id, overdue_batch_id])).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.commit()


def test_model_upload_metrics_push_and_edge_decision():
    import hashlib
    from pathlib import Path
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.device import DeviceModel
    from app.models.model_release import ModelReleaseModel
    from app.services.model_service import get_model_releases_dir
    import os

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    edge_headers = {"X-API-Key": settings.API_KEY}

    tag = uuid4().hex[:8].upper()
    version_tag = f"yolov8n-test-{tag}"
    device_id = f"EDGE-MDL-{tag}"
    release_id = None
    stored_file = None
    onnx_src = Path(__file__).resolve().parents[2] / "edge" / "models" / "weights" / "best_v3.onnx"
    assert onnx_src.is_file()
    expected_sha = hashlib.sha256(onnx_src.read_bytes()).hexdigest()

    csv_payload = (
        b"epoch, train/box_loss, train/cls_loss, metrics/precision(B), metrics/recall(B), metrics/mAP50(B), metrics/mAP50-95(B), val/box_loss, val/cls_loss\n"
        b"1, 1.45, 2.10, 0.7200, 0.6800, 0.7500, 0.5100, 1.32, 1.85\n"
        b"50, 0.42, 0.31, 0.9200, 0.9000, 0.9450, 0.7810, 0.48, 0.39\n"
    )
    drive_url = "https://drive.google.com/drive/folders/ovalens-model-weights-test"
    colab_url = "https://colab.research.google.com/drive/ovalens-training-notebook"

    try:
        # 1. Reject invalid file extension & invalid URL schemes
        bad = client.post(
            "/api/v1/models/upload",
            headers=admin_headers,
            data={"version_tag": f"bad-{tag}"},
            files={"file": ("notes.txt", b"not-a-model", "text/plain")},
        )
        assert bad.status_code == 422

        with onnx_src.open("rb") as fh:
            bad_url = client.post(
                "/api/v1/models/upload",
                headers=admin_headers,
                data={
                    "version_tag": f"badurl-{tag}",
                    "artifacts_url": "javascript:alert(1)",
                },
                files={"file": ("best_v3.onnx", fh, "application/octet-stream")},
            )
        assert bad_url.status_code == 422

        # 2. Upload real two-class ONNX + results.csv metrics + optional Drive/Colab provenance links
        with onnx_src.open("rb") as fh:
            up = client.post(
                "/api/v1/models/upload",
                headers=admin_headers,
                data={
                    "version_tag": version_tag,
                    "notes": "Test darkroom release",
                    "dataset_summary": "500 IP-Kayumanggi eggs",
                    "artifacts_url": drive_url,
                    "notebook_url": colab_url,
                },
                files={
                    "file": ("best_v3.onnx", fh, "application/octet-stream"),
                    "results_csv": ("results.csv", csv_payload, "text/csv"),
                },
            )
        assert up.status_code == 201, up.text
        rel = up.json()
        release_id = rel["release_id"]
        stored_file = rel["stored_filename"]
        assert rel["sha256"] == expected_sha
        assert rel["input_shape"] == "1x3x640x640"
        assert rel["artifacts_url"] == drive_url
        assert rel["notebook_url"] == colab_url
        assert rel["metrics"]["map50"] == pytest.approx(94.5, abs=0.1)
        assert rel["metrics"]["precision"] == pytest.approx(92.0, abs=0.1)
        assert rel["metrics"]["recall"] == pytest.approx(90.0, abs=0.1)
        assert rel["metrics"]["f1"] == pytest.approx(90.99, abs=0.05)
        assert rel["metrics"]["epochs"] == 50
        assert rel["metrics"]["benchmark_ms"] > 0
        history = rel["metrics"]["training_history"]
        assert len(history) == 2
        assert history[0]["epoch"] == 1 and history[0]["train_box_loss"] == pytest.approx(1.45, abs=0.001)
        assert history[1]["epoch"] == 50 and history[1]["map50"] == pytest.approx(94.5, abs=0.1)

        # 3. List & download via Edge API key
        listed = client.get("/api/v1/models", headers=admin_headers)
        assert listed.status_code == 200
        assert any(item["release_id"] == release_id for item in listed.json())

        dl = client.get(f"/api/v1/models/{release_id}/download", headers=edge_headers)
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == expected_sha

        # 3b. Edit release metadata, metrics, and provenance URLs (binary sha256 stays immutable)
        edited_tag = f"{version_tag}-edited"
        patch_bad = client.patch(
            f"/api/v1/models/{release_id}",
            headers=admin_headers,
            data={"notebook_url": "ftp://invalid.example.com/nb"},
        )
        assert patch_bad.status_code == 422

        patch_ok = client.patch(
            f"/api/v1/models/{release_id}",
            headers=admin_headers,
            data={
                "version_tag": edited_tag,
                "notes": "Updated darkroom notes",
                "map50": "96.2",
                "artifacts_url": "",
                "notebook_url": "https://colab.research.google.com/drive/updated-notebook",
            },
        )
        assert patch_ok.status_code == 200, patch_ok.text
        edited = patch_ok.json()
        assert edited["version_tag"] == edited_tag
        assert edited["sha256"] == expected_sha
        assert edited["notes"] == "Updated darkroom notes"
        assert edited["artifacts_url"] is None
        assert edited["notebook_url"] == "https://colab.research.google.com/drive/updated-notebook"
        assert edited["metrics"]["map50"] == pytest.approx(96.2, abs=0.05)
        assert len(edited["metrics"]["training_history"]) == 2
        version_tag = edited_tag

        # 4. Register test station, push release, test 409 delete guard, Decline & Accept
        assert client.post("/api/v1/devices/register", headers=edge_headers, json={
            "device_id": device_id,
            "device_name": "Model Rollout Test Station",
            "hardware_platform": "Jetson",
            "model_version": "best.onnx",
        }).status_code == 200

        push1 = client.post(f"/api/v1/models/{release_id}/push/{device_id}", headers=admin_headers)
        assert push1.status_code == 200
        assert push1.json()["model_sync"]["status"] == "PENDING"
        assert push1.json()["model_sync"]["revision"] == 1

        # Pending release cannot be deleted while awaiting station approval
        assert client.delete(f"/api/v1/models/{release_id}", headers=admin_headers).status_code == 409

        dec = client.post(f"/api/v1/devices/{device_id}/model-decision", headers=edge_headers, json={
            "revision": 1,
            "decision": "DECLINED",
            "operator_name": "Bench Tester",
            "reason": "Testing decline path",
        })
        assert dec.status_code == 200
        assert dec.json()["model_sync"]["status"] == "DECLINED"

        push2 = client.post(f"/api/v1/models/{release_id}/push/{device_id}", headers=admin_headers)
        assert push2.status_code == 200
        assert push2.json()["model_sync"]["revision"] == 2

        acc = client.post(f"/api/v1/devices/{device_id}/model-decision", headers=edge_headers, json={
            "revision": 2,
            "decision": "ACCEPTED",
            "operator_name": "Bench Tester",
            "applied_model_version": version_tag,
        })
        assert acc.status_code == 200
        assert acc.json()["model_sync"]["status"] == "ACCEPTED"
        assert acc.json()["model_version"] == version_tag

        # Now delete succeeds cleanly
        assert client.delete(f"/api/v1/models/{release_id}", headers=admin_headers).status_code == 204
        release_id = None
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(
                AuditLogModel.entity_id.in_([device_id, f"yolov8n-test-{tag}", version_tag])
            ).delete(synchronize_session=False)
            if release_id:
                db.query(ModelReleaseModel).filter(ModelReleaseModel.release_id == release_id).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.commit()
        if stored_file:
            fp = os.path.join(get_model_releases_dir(), stored_file)
            if os.path.isfile(fp):
                os.remove(fp)


def test_session_sequence_uniqueness_lock_prevents_intra_session_duplicates():
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from sqlalchemy.exc import IntegrityError
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel
    from app.models.device import DeviceModel
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    tag = uuid4().hex[:6].upper()
    device_id = f"DEV-SEQ-{tag}"
    batch_id = f"BATCH-SEQ-{tag}"
    session_id = uuid4()
    now = datetime.now(timezone.utc)

    try:
        with SessionLocal() as db:
            db.add(DeviceModel(device_id=device_id, device_name="Sequence Lock Rig", status="ONLINE"))
            db.add(BatchModel(
                batch_id=batch_id,
                batch_code=f"BATCH SEQ {tag}",
                breed="KAYUMANGGI",
                incubator_id="INC-SEQ",
                initial_egg_count=50,
                set_date=now,
                target_hatch_date=now + timedelta(days=28),
                current_stage="DAY_10",
            ))
            db.flush()
            db.add(CandlingSessionModel(
                session_id=session_id,
                batch_id=batch_id,
                device_id=device_id,
                operator_name="Seq Tester",
                stage="DAY_10",
                started_at=now,
            ))
            db.flush()

            db.add(EggScanModel(
                scan_id=uuid4(),
                session_id=session_id,
                batch_id=batch_id,
                sequence_number=1,
                final_class="FERTILE",
                confidence=0.95,
                inference_ms=11,
                routing_action="ACCEPT",
                scanned_at=now,
            ))
            db.commit()

            db.add(EggScanModel(
                scan_id=uuid4(),
                session_id=session_id,
                batch_id=batch_id,
                sequence_number=1,
                final_class="INFERTILE",
                confidence=0.90,
                inference_ms=12,
                routing_action="REJECT",
                scanned_at=now,
            ))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            db.add(EggScanModel(
                scan_id=uuid4(),
                session_id=session_id,
                batch_id=batch_id,
                sequence_number=2,
                final_class="INFERTILE",
                confidence=0.90,
                inference_ms=12,
                routing_action="REJECT",
                scanned_at=now,
            ))
            db.commit()
    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.session_id == session_id).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.commit()


def test_batch_reuse_allocates_unique_sets_and_resolves_offline_conflicts():
    from datetime import datetime, timezone
    from uuid import uuid4
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.batch import BatchModel
    from app.models.device import DeviceModel
    from app.models.scan import EggScanModel
    from app.models.session import CandlingSessionModel

    tag = uuid4().hex[:6].upper()
    device_id = f"DEV-SET-{tag}"
    batch_id = f"BATCH-SET-{tag}"
    s1, s2, s3 = str(uuid4()), str(uuid4()), str(uuid4())
    headers = {"X-API-Key": settings.API_KEY}
    now = datetime.now(timezone.utc)

    try:
        dev = client.post("/api/v1/devices/register", headers=headers, json={
            "device_id": device_id,
            "device_name": "Set Allocation Rig",
            "hardware_platform": "RPi5",
            "model_version": "best_v3.onnx",
        })
        assert dev.status_code == 200, dev.text

        reg = client.post("/api/v1/batches/register", headers=headers, json={
            "batch_id": batch_id,
            "batch_code": f"BATCH SET {tag}",
            "breed": "KAYUMANGGI",
            "incubator_id": "INC-SET",
            "initial_egg_count": 50,
            "set_date": now.isoformat(),
            "device_id": device_id,
            "operator_name": "Set Tester",
        })
        assert reg.status_code == 200, reg.text

        r1 = client.post("/api/v1/sessions", headers=headers, json={
            "session_id": s1, "batch_id": batch_id, "device_id": device_id,
            "stage": "DAY_10", "operator_name": "Set Tester", "started_at": now.isoformat(),
        })
        assert r1.status_code == 200 and r1.json()["set_number"] == 1

        r2 = client.post("/api/v1/sessions", headers=headers, json={
            "session_id": s2, "batch_id": batch_id, "device_id": device_id,
            "stage": "DAY_10", "set_number": 2, "operator_name": "Set Tester", "started_at": now.isoformat(),
        })
        assert r2.status_code == 200 and r2.json()["set_number"] == 2

        # Simulate a second offline rig claiming set_number=2 too; backend resolves it to Set 3 cleanly
        r3 = client.post("/api/v1/sessions", headers=headers, json={
            "session_id": s3, "batch_id": batch_id, "device_id": device_id,
            "stage": "DAY_10", "set_number": 2, "operator_name": "Set Tester", "started_at": now.isoformat(),
        })
        assert r3.status_code == 200 and r3.json()["set_number"] == 3

        sync = client.post("/api/v1/scans/sync", headers=headers, json={
            "scans": [
                {
                    "scan_id": str(uuid4()), "session_id": s1, "batch_id": batch_id,
                    "sequence_number": 1, "final_class": "FERTILE", "confidence": 0.94,
                    "inference_ms": 11, "routing_action": "ACCEPT", "scanned_at": now.isoformat(),
                },
                {
                    "scan_id": str(uuid4()), "session_id": s2, "batch_id": batch_id,
                    "sequence_number": 1, "final_class": "INFERTILE", "confidence": 0.91,
                    "inference_ms": 14, "routing_action": "REJECT", "scanned_at": now.isoformat(),
                },
            ]
        })
        assert sync.status_code == 200

        search = client.get(f"/api/v1/scans/search?batch_id={batch_id}", headers=headers)
        assert search.status_code == 200
        returned_sets = sorted(item["set_number"] for item in search.json()["items"])
        assert returned_sets == [1, 2]

        active = client.get("/api/v1/batches/active", headers=headers)
        assert active.status_code == 200
        row = next(item for item in active.json() if item["batch_id"] == batch_id)
        assert row["session_count"] == 3
        assert row["max_set_number"] == 3

        # Search supports 'Set N' and sorts sequence_number grouped cleanly by set_number
        set2_search = client.get(f"/api/v1/scans/search?batch_id={batch_id}&q=Set+2", headers=headers)
        assert set2_search.status_code == 200
        assert [item["set_number"] for item in set2_search.json()["items"]] == [2]

        seq_sorted = client.get(f"/api/v1/scans/search?batch_id={batch_id}&sort=sequence_number&order=asc", headers=headers)
        assert seq_sorted.status_code == 200
        assert [item["set_number"] for item in seq_sorted.json()["items"]] == [1, 2]

        # Conflicting sequence_number with a different scan_id returns 409 instead of 500
        seq_conflict = client.post("/api/v1/scans/sync", headers=headers, json={
            "scans": [{
                "scan_id": str(uuid4()), "session_id": s1, "batch_id": batch_id,
                "sequence_number": 1, "final_class": "FERTILE", "confidence": 0.95,
                "inference_ms": 10, "routing_action": "ACCEPT", "scanned_at": now.isoformat(),
            }]
        })
        assert seq_conflict.status_code == 409

        # Intra-payload duplicate (session_id, sequence_number) returns 409 cleanly
        intra_conflict = client.post("/api/v1/scans/sync", headers=headers, json={
            "scans": [
                {
                    "scan_id": str(uuid4()), "session_id": s3, "batch_id": batch_id,
                    "sequence_number": 1, "final_class": "FERTILE", "confidence": 0.95,
                    "inference_ms": 10, "routing_action": "ACCEPT", "scanned_at": now.isoformat(),
                },
                {
                    "scan_id": str(uuid4()), "session_id": s3, "batch_id": batch_id,
                    "sequence_number": 1, "final_class": "INFERTILE", "confidence": 0.91,
                    "inference_ms": 12, "routing_action": "REJECT", "scanned_at": now.isoformat(),
                },
            ]
        })
        assert intra_conflict.status_code == 409

        # Re-registering an existing session_id under a different valid batch fails cleanly with 409
        other_batch_id = f"OTHER-{batch_id}"
        reg2 = client.post("/api/v1/batches/register", headers=headers, json={
            "batch_id": other_batch_id,
            "batch_code": f"OTHER BATCH {tag}",
            "breed": "ITIM",
            "incubator_id": "INC-SET",
            "initial_egg_count": 30,
            "set_date": now.isoformat(),
            "device_id": device_id,
            "operator_name": "Set Tester",
        })
        assert reg2.status_code == 200
        sess_mismatch = client.post("/api/v1/sessions", headers=headers, json={
            "session_id": s1, "batch_id": other_batch_id, "device_id": device_id,
            "stage": "DAY_10", "operator_name": "Set Tester", "started_at": now.isoformat(),
        })
        assert sess_mismatch.status_code == 409
    finally:
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id.in_([batch_id, f"OTHER-{batch_id}", device_id])).delete(synchronize_session=False)
            db.query(EggScanModel).filter(EggScanModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id.in_([batch_id, f"OTHER-{batch_id}"])).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.commit()


def test_custom_breed_batch_endpoints_backup_and_report():
    """Issue #9 regression test: custom string breeds work across analytics, forecast, inventory, backup, and reports."""
    import gzip
    import json
    import os
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    import app.services.report_service as report_mod
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel
    from app.models.breed import BreedModel
    from app.models.device import DeviceModel
    from app.models.session import CandlingSessionModel, CandlingStage
    from app.models.scan import EggScanModel, FertilityClass, RoutingAction
    from app.services.backup_service import BACKUP_DIR, BackupService
    from app.services.report_service import ReportService

    tag = uuid4().hex[:8].upper()
    custom_breed = f"CUST_{tag}"[:24]
    batch_id = f"B-CB-{tag}"
    device_id = f"DEV-CB-{tag}"
    session_id = uuid4()
    scan_ids = [uuid4() for _ in range(5)]
    now = datetime.now(timezone.utc)
    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200, admin_login.text
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    backup_filename = None

    try:
        # 1. Register custom breed
        breed_res = client.post(
            "/api/v1/breeds",
            headers=admin_headers,
            json={"breed_code": custom_breed, "display_name": f"Custom Test {tag}"},
        )
        assert breed_res.status_code in (200, 201), breed_res.text

        # 2. Create batch with custom breed
        batch_res = client.post(
            "/api/v1/batches",
            headers=admin_headers,
            json={
                "batch_id": batch_id,
                "batch_code": f"CB-{tag}",
                "breed": custom_breed,
                "incubator_id": "INC-CB-01",
                "initial_egg_count": 20,
                "set_date": (now - timedelta(days=10)).isoformat(),
                "target_hatch_date": (now + timedelta(days=18)).isoformat(),
            },
        )
        assert batch_res.status_code in (200, 201), batch_res.text
        batch_id = batch_res.json()["batch_id"]
        assert batch_res.json()["breed"] == custom_breed

        # 3. Seed device + session + 4 fertile / 1 infertile (80.0% fertility vs 88.5% fallback => WARNING path)
        with SessionLocal() as db:
            db.add(DeviceModel(device_id=device_id, device_name="Custom Breed Test Rig"))
            db.commit()
            db.add(CandlingSessionModel(
                session_id=session_id,
                batch_id=batch_id,
                device_id=device_id,
                stage=CandlingStage.DAY_10,
                operator_name="CB Tester",
                started_at=now - timedelta(minutes=10),
                ended_at=now,
                total_scanned=5,
                fertile_count=4,
                infertile_count=1,
            ))
            db.commit()
            scans = []
            for idx, sid in enumerate(scan_ids, start=1):
                is_fertile = idx <= 4
                scans.append(EggScanModel(
                    scan_id=sid,
                    session_id=session_id,
                    batch_id=batch_id,
                    sequence_number=idx,
                    final_class=FertilityClass.FERTILE if is_fertile else FertilityClass.INFERTILE,
                    confidence=0.94,
                    inference_ms=15,
                    routing_action=RoutingAction.ACCEPT if is_fertile else RoutingAction.REJECT,
                    detections=[],
                    scanned_at=now,
                ))
            db.add_all(scans)
            db.commit()

        # 4. Analytics endpoint accepts custom breed
        ana = client.get(f"/api/v1/batches/{batch_id}/analytics", headers=admin_headers)
        assert ana.status_code == 200, ana.text
        assert ana.json()["breed"] == custom_breed

        # 5. Forecast endpoint accepts custom breed & WARNING advisory does not dereference .value
        fc = client.get(f"/api/v1/batches/{batch_id}/forecast", headers=admin_headers)
        assert fc.status_code == 200, fc.text
        fc_json = fc.json()
        assert fc_json["breed"] == custom_breed
        assert fc_json["anomaly_status"] == "WARNING"
        assert any(custom_breed in note for note in fc_json["advisory_notes"])

        # 6. Inventory endpoint accepts custom breed
        inv = client.get(f"/api/v1/batches/{batch_id}/inventory", headers=admin_headers)
        assert inv.status_code == 200, inv.text
        assert inv.json()["breed"] == custom_breed

        # 7. Backup snapshot serializes custom-breed batch cleanly as string
        with SessionLocal() as db:
            meta = BackupService.create_database_snapshot(db, triggered_by="Issue9RegressionTest")
            backup_filename = meta["filename"]
            backup_path = os.path.join(BACKUP_DIR, backup_filename)
            with gzip.open(backup_path, "rt", encoding="utf-8") as fh:
                snapshot = json.load(fh)
            match = [b for b in snapshot["data"]["batches"] if b["batch_id"] == batch_id]
            assert match and match[0]["breed"] == custom_breed
            breed_match = [br for br in snapshot["data"]["breeds"] if br["breed_code"] == custom_breed]
            assert breed_match and breed_match[0]["display_name"] == f"Custom Test {tag}"

        # 8. Report PDF generation (and plain-text fallback) succeed with custom breed string
        with SessionLocal() as db:
            pdf_bytes = ReportService.generate_batch_pdf(db, batch_id)
            assert isinstance(pdf_bytes, bytes) and len(pdf_bytes) > 0
            orig_flag = report_mod._HAVE_REPORTLAB
            try:
                report_mod._HAVE_REPORTLAB = False
                txt_bytes = ReportService.generate_batch_pdf(db, batch_id)
                assert custom_breed.encode("utf-8") in txt_bytes
            finally:
                report_mod._HAVE_REPORTLAB = orig_flag
    finally:
        if backup_filename:
            try:
                os.remove(os.path.join(BACKUP_DIR, backup_filename))
            except OSError:
                pass
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete(synchronize_session=False)
            db.query(DeviceModel).filter(DeviceModel.device_id == device_id).delete(synchronize_session=False)
            db.query(BreedModel).filter(BreedModel.breed_code == custom_breed).delete(synchronize_session=False)
            db.commit()


def test_must_change_password_enforced_on_backend():
    """Users with must_change_password=True can only call /auth/me, /auth/logout, and /users/me/password."""
    from uuid import uuid4
    from app.core.database import SessionLocal
    from app.models.user import UserModel

    admin_login = client.post("/api/v1/auth/login", json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    email = f"temp-{uuid4().hex[:8]}@ovalens.fu.edu.ph"
    temp_pw = "TempPass@123"
    new_pw = "NewStrong@456"
    created_id = None
    try:
        res = client.post(
            "/api/v1/users",
            headers=admin_headers,
            json={"email": email, "full_name": "Temp User", "role": "OPERATOR", "password": temp_pw},
        )
        assert res.status_code in (200, 201), res.text
        created_id = res.json()["user_id"]
        assert res.json().get("must_change_password") is True

        login_res = client.post("/api/v1/auth/login", json={"email": email, "password": temp_pw})
        assert login_res.status_code == 200
        tmp_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        # Allowed endpoints
        assert client.get("/api/v1/auth/me", headers=tmp_headers).status_code == 200
        # Blocked endpoints
        assert client.get("/api/v1/batches", headers=tmp_headers).status_code == 403
        assert client.get("/api/v1/analytics/overview", headers=tmp_headers).status_code == 403
        # Updating password clears guard
        pw_res = client.patch(
            "/api/v1/users/me/password",
            headers=tmp_headers,
            json={"current_password": temp_pw, "new_password": new_pw},
        )
        assert pw_res.status_code == 200, pw_res.text
        assert client.get("/api/v1/batches", headers=tmp_headers).status_code == 200
    finally:
        if created_id:
            with SessionLocal() as db:
                db.query(UserModel).filter(UserModel.user_id == created_id).delete(synchronize_session=False)
                db.commit()



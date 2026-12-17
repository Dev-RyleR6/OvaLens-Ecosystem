import gzip
import io
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/batches"),
        ("GET", "/api/v1/batches/active"),
        ("POST", "/api/v1/batches/check-milestones"),
        ("GET", "/api/v1/batches/BATCH-2026-08-KAY-01"),
        ("GET", "/api/v1/batches/BATCH-2026-08-KAY-01/analytics"),
        ("GET", "/api/v1/batches/BATCH-2026-08-KAY-01/forecast"),
        ("GET", "/api/v1/batches/BATCH-2026-08-KAY-01/summary"),
        ("GET", "/api/v1/batches/BATCH-2026-08-KAY-01/inventory"),
        ("GET", "/api/v1/sessions"),
        ("GET", "/api/v1/scans"),
        ("GET", "/api/v1/scans/search"),
        ("GET", "/api/v1/analytics/overview"),
        ("GET", "/api/v1/analytics/breed-comparison"),
        ("GET", "/api/v1/analytics/mortality-trends"),
        ("GET", "/api/v1/analytics/mortality-progression"),
        ("GET", "/api/v1/analytics/economic-yield"),
        ("GET", "/api/v1/settings"),
    ],
)
def test_protected_read_endpoints_reject_unauthenticated_requests(method, path):
    response = client.request(method, path)
    assert response.status_code == 401


def test_logout_revokes_jwt_and_blocks_replay():
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel
    from app.models.revoked_token import RevokedTokenModel

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/batches", headers=headers).status_code == 401

    with SessionLocal() as db:
        db.query(AuditLogModel).filter(AuditLogModel.action == "USER_LOGOUT").delete(synchronize_session=False)
        db.query(RevokedTokenModel).delete(synchronize_session=False)
        db.commit()


def test_suspended_account_login_rejected_with_403():
    from app.core.database import SessionLocal
    from app.core.security import get_password_hash
    from app.models.user import UserModel, UserRole

    uid = uuid4()
    email = f"suspended_{uid.hex[:8]}@ovalens.fu.edu.ph"
    with SessionLocal() as db:
        db.add(
            UserModel(
                user_id=uid,
                email=email,
                hashed_password=get_password_hash("ValidPass@123"),
                full_name="Suspended Op",
                role=UserRole.OPERATOR,
                is_active=False,
            )
        )
        db.commit()
    try:
        res = client.post("/api/v1/auth/login", json={"email": email, "password": "ValidPass@123"})
        assert res.status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(UserModel).filter(UserModel.user_id == uid).delete(synchronize_session=False)
            db.commit()


def test_login_rate_limiter_blocks_after_ten_failed_attempts():
    from app.api.v1.endpoints import auth as auth_ep
    from app.core.database import SessionLocal
    from app.models.audit import AuditLogModel

    target_email = f"bruteforce_{uuid4().hex[:8]}@ovalens.fu.edu.ph"
    auth_ep._login_attempts.clear()
    try:
        for _ in range(10):
            res = client.post("/api/v1/auth/login", json={"email": target_email, "password": "wrong"})
            assert res.status_code == 401
        blocked = client.post("/api/v1/auth/login", json={"email": target_email, "password": "wrong"})
        assert blocked.status_code == 429
    finally:
        auth_ep._login_attempts.clear()
        with SessionLocal() as db:
            db.query(AuditLogModel).filter(AuditLogModel.entity_id == target_email).delete(synchronize_session=False)
            db.commit()


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://metadata.google.internal/computeMetadata/v1",
        "file:///etc/passwd",
        "http://user:pass@192.168.1.50:8008",
        "http://192.168.1.50:8008?redirect=http://evil",
        "http://0.0.0.0:8008",
    ],
)
def test_device_registration_blocks_ssrf_edge_urls(bad_url):
    from app.core.config import settings

    res = client.post(
        "/api/v1/devices/register",
        headers={"X-API-Key": settings.API_KEY},
        json={
            "device_id": f"SSRF-{uuid4().hex[:8]}",
            "device_name": "Malicious Edge",
            "edge_url": bad_url,
        },
    )
    assert res.status_code == 422


def test_security_headers_present_on_api_responses():
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert res.headers.get("cache-control") == "no-store"


def test_backend_csv_export_neutralizes_formula_injection():
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.batch import BatchModel, BatchStage, BatchStatus, DuckBreed
    from app.models.device import DeviceModel
    from app.models.scan import EggScanModel, FertilityClass, RoutingAction
    from app.models.session import CandlingSessionModel, CandlingStage
    from app.services.report_service import ReportService

    tag = uuid4().hex[:6].upper()
    batch_id = f"=CMD|{tag}"
    session_id = uuid4()
    scan_id = uuid4()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add(
            BatchModel(
                batch_id=batch_id,
                batch_code=f"SAFE-{tag}",
                breed=DuckBreed.KAYUMANGGI,
                incubator_id="INC-1",
                initial_egg_count=10,
                set_date=now,
                target_hatch_date=now,
                current_stage=BatchStage.SETTING,
                status=BatchStatus.INCUBATING,
            )
        )
        db.flush()
        dev = db.query(DeviceModel).first()
        db.add(
            CandlingSessionModel(
                session_id=session_id,
                batch_id=batch_id,
                device_id=dev.device_id,
                stage=CandlingStage.DAY_10,
                operator_name="Tester",
                started_at=now,
            )
        )
        db.flush()
        db.add(
            EggScanModel(
                scan_id=scan_id,
                session_id=session_id,
                batch_id=batch_id,
                sequence_number=1,
                final_class=FertilityClass.FERTILE,
                confidence=0.95,
                inference_ms=10,
                routing_action=RoutingAction.ACCEPT,
                scanned_at=now,
            )
        )
        db.commit()
    try:
        with SessionLocal() as db:
            csv_text = ReportService.generate_batch_csv(db, batch_id)
        assert f"',{batch_id}" not in csv_text
        assert f"'{batch_id}" in csv_text
    finally:
        with SessionLocal() as db:
            db.query(EggScanModel).filter(EggScanModel.scan_id == scan_id).delete(synchronize_session=False)
            db.query(CandlingSessionModel).filter(CandlingSessionModel.session_id == session_id).delete(synchronize_session=False)
            db.query(BatchModel).filter(BatchModel.batch_id == batch_id).delete(synchronize_session=False)
            db.commit()


def test_model_upload_rejects_traversal_tag_and_oversized_csv():
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ovalens.fu.edu.ph", "password": "Admin@123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    bad_tag = client.post(
        "/api/v1/models/upload",
        headers=headers,
        data={"version_tag": "../evil"},
        files={"file": ("m.onnx", b"dummy", "application/octet-stream")},
    )
    assert bad_tag.status_code == 422

    oversized_csv = b"epoch,metrics/mAP50(B)\n" + (b"1,0.95\n" * 800000)
    too_big = client.post(
        "/api/v1/models/upload",
        headers=headers,
        data={"version_tag": f"v-{uuid4().hex[:6]}"},
        files={
            "file": ("m.onnx", b"dummy", "application/octet-stream"),
            "results_csv": ("results.csv", io.BytesIO(oversized_csv), "text/csv"),
        },
    )
    assert too_big.status_code == 413


def test_backup_restore_rejects_oversized_decompressed_archive(tmp_path, monkeypatch):
    from app.services import backup_service

    monkeypatch.setattr(backup_service, "MAX_BACKUP_DECOMPRESSED_BYTES", 64)
    archive = tmp_path / "bomb.json.gz"
    with gzip.open(archive, "wt", encoding="utf-8") as fh:
        json.dump({"data": {"padding": "A" * 256}}, fh)

    with pytest.raises(ValueError, match="maximum decompressed size"):
        backup_service.BackupService.restore_database_snapshot(None, str(archive))


def test_production_config_rejects_default_secrets():
    from app.core.config import Settings

    with pytest.raises(ValueError, match="API_KEY"):
        Settings(ENVIRONMENT="production", API_KEY="dev-api-key-123", JWT_SECRET="X" * 40)

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(ENVIRONMENT="production", API_KEY="prod-strong-key-999", JWT_SECRET="short")


def test_fallback_crypto_uses_random_salt_and_rejects_alg_none():
    import base64
    from app.core import security

    orig_passlib, orig_jose = security._HAVE_PASSLIB, security._HAVE_JOSE
    try:
        security._HAVE_PASSLIB = False
        security._HAVE_JOSE = False
        h1 = security.get_password_hash("Secret@123")
        h2 = security.get_password_hash("Secret@123")
        assert h1 != h2
        assert security.verify_password("Secret@123", h1) is True

        header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
        payload = base64.urlsafe_b64encode(b'{"sub":"admin","exp":9999999999}').decode().rstrip("=")
        assert security.decode_access_token(f"{header}.{payload}.") is None
    finally:
        security._HAVE_PASSLIB = orig_passlib
        security._HAVE_JOSE = orig_jose

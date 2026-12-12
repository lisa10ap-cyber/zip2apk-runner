"""FastAPI endpoint integration tests (executed via pytest in CI)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models.schemas import ApkArtifactInfo, BuildStatus


def _build_sample_zip_bytes(valid: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if valid:
            zf.writestr("Demo/settings.gradle.kts", 'rootProject.name = "Demo"\ninclude(":app")')
            zf.writestr("Demo/build.gradle.kts", "// root")
            zf.writestr(
                "Demo/app/build.gradle.kts",
                'plugins { id("com.android.application") }\nandroid { namespace = "com.demo.app" }',
            )
            zf.writestr("Demo/app/src/main/AndroidManifest.xml", "<manifest />")
            zf.writestr("Demo/app/src/main/java/com/demo/app/MainActivity.kt", "class MainActivity")
        else:
            zf.writestr("../../evil.txt", "blocked")
    return buf.getvalue()


def _build_valid_apk_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", "<manifest />")
        zf.writestr("classes.dex", b"dex\n035\x00")
    return buf.getvalue()


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        api_key="test-secret-api-key",
        public_base_url="https://zip2apk.example.com",
        allowed_origins=("https://zip2apk.example.com",),
        storage_dir=tmp_path,
        github_token="ghp_testtoken1234567890",
        github_repo_owner="demo-owner",
        github_repo_name="zip2apk-runner",
        github_workflow_file="android-build.yml",
        github_ref="main",
        github_api_base="https://api.github.com",
        max_upload_bytes=5 * 1024 * 1024,
        max_extracted_bytes=20 * 1024 * 1024,
        max_files=500,
        max_compression_ratio=100.0,
        max_concurrent_builds=2,
        daily_build_limit=10,
        monthly_build_minutes_limit=1800,
        estimated_minutes_per_build=6,
        job_ttl_seconds=3600,
        artifact_ttl_seconds=3600,
        rate_limit_per_minute=100,
    )
    app = create_app(settings)
    return TestClient(app)


def test_health_endpoint_is_public(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["release_builds_enabled"] is False


def test_auth_verify_endpoint(client: TestClient) -> None:
    unauth = client.get("/api/v1/auth/verify")
    assert unauth.status_code == 401

    auth = client.get(
        "/api/v1/auth/verify",
        headers={"Authorization": "Bearer test-secret-api-key"},
    )
    assert auth.status_code == 200
    body = auth.json()
    assert body["authenticated"] is True
    assert body["ready_for_cloud_builds"] is True


def test_upload_requires_auth(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/upload",
        files={"file": ("demo.zip", _build_sample_zip_bytes(), "application/zip")},
    )
    assert resp.status_code == 401


def test_upload_rejects_zip_slip(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/upload",
        headers={"Authorization": "Bearer test-secret-api-key"},
        files={"file": ("evil.zip", _build_sample_zip_bytes(valid=False), "application/zip")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "PATH_TRAVERSAL"


def test_full_upload_status_logs_download_and_delete_flow(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = {"Authorization": "Bearer test-secret-api-key", "X-Client-Id": "android-device-1"}

    # 1. Upload valid Android ZIP
    up = client.post(
        "/api/v1/upload",
        headers=headers,
        files={"file": ("demo.zip", _build_sample_zip_bytes(valid=True), "application/zip")},
    )
    assert up.status_code == 201
    data = up.json()
    build_id = data["build_id"]
    assert data["status"] == "VALIDATING"
    assert data["project_info"]["selected_module"] == ":app"

    # 2. Simulate cloud runner completing APK build and attaching validated APK
    apk_bytes = _build_valid_apk_bytes()
    jm = client.app.state.job_manager
    st = client.app.state.storage
    jm.transition(build_id, BuildStatus.QUEUED, "Queued")
    jm.transition(build_id, BuildStatus.BUILDING, "Compiling")
    _, sha = st.save_apk_bytes(build_id, "app-debug.apk", apk_bytes)
    jm.attach_artifact(build_id, ApkArtifactInfo(filename="app-debug.apk", size_bytes=len(apk_bytes), sha256=sha))
    jm.transition(build_id, BuildStatus.SUCCESS, "Build succeeded")

    # 3. Fetch logs
    logs_resp = client.get(f"/api/v1/build/{build_id}/logs", headers=headers)
    assert logs_resp.status_code == 200
    assert logs_resp.json()["line_count"] >= 2

    # 4. Download APK
    dl_resp = client.get(f"/api/v1/build/{build_id}/download", headers=headers)
    assert dl_resp.status_code == 200
    assert dl_resp.headers["x-apk-sha256"] == sha
    assert dl_resp.content == apk_bytes

    # 5. Cross-user isolation check
    other_headers = {"Authorization": "Bearer test-secret-api-key", "X-Client-Id": "other-phone"}
    denied = client.get(f"/api/v1/build/{build_id}/status", headers=other_headers)
    assert denied.status_code == 403

    # 6. Delete job
    del_resp = client.delete(f"/api/v1/build/{build_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

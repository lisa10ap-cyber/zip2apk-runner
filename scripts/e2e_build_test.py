#!/usr/bin/env python3
"""True End-to-End ZIP-to-APK Build Verification Script.

Exercises the complete ZIP2APK pipeline against a real Android Gradle project:
1. Validates sample_projects/hello_zip2apk.zip using zip_processor.validate_zip_archive
2. Detects project root, application module, JDK, and Gradle task using project_detector
3. Creates and transitions a BuildJob through JobManager + QuotaGuard
4. Safely extracts the ZIP into an ephemeral isolated sandbox directory
5. Executes the actual detected Gradle task (e.g. :app:assembleDebug) with Android SDK
6. Locates the real generated Debug APK and validates it via LocalJobStorage.save_apk_bytes
7. Verifies SHA-256 integrity, AndroidManifest.xml + classes.dex inside the APK, and cleanup
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.models.schemas import ApkArtifactInfo, BuildStatus
from app.security.auth import derive_owner_hash
from app.services.job_manager import JobManager
from app.services.project_detector import detect_android_project
from app.services.quota_guard import QuotaGuard
from app.services.zip_processor import safe_extract_zip, validate_zip_archive
from app.storage.local_storage import LocalJobStorage


def main() -> int:
    sample_zip = REPO_ROOT / "sample_projects" / "hello_zip2apk.zip"
    if not sample_zip.exists():
        print(f"ERROR: Sample project ZIP not found at {sample_zip}")
        return 1

    print(f"[1/6] Validating ZIP archive: {sample_zip.name} ({sample_zip.stat().st_size} bytes)")
    summary = validate_zip_archive(sample_zip)
    print(f"      Passed ZIP security & CRC validation ({summary.file_count} files).")

    print("[2/6] Running Android Gradle project detector...")
    info = detect_android_project(sample_zip, summary, fallback_name="HelloZip2Apk")
    if not info.is_valid_android:
        print(f"ERROR: Project detection failed: {info.errors}")
        return 1
    print(
        f"      Detected Android project: name={info.project_name}, root={info.project_root}, "
        f"module={info.selected_module}, task={info.recommended_task}, jdk={info.recommended_jdk}"
    )

    with tempfile.TemporaryDirectory(prefix="zip2apk_e2e_") as tmp_str:
        tmp_root = Path(tmp_str)
        storage = LocalJobStorage(tmp_root / "storage")
        quota = QuotaGuard(max_concurrent_builds=2, daily_build_limit=20, monthly_minutes_limit=1800)
        jobs = JobManager(storage=storage, quota_guard=quota, job_ttl_seconds=3600)

        owner = derive_owner_hash("e2e-key", "e2e-device")
        job = jobs.create_job(owner, sample_zip.name, sample_zip.stat().st_size, info)
        storage.save_upload_bytes(job.build_id, sample_zip.read_bytes())

        print(f"[3/6] Created build job {job.build_id} (status={job.status.value})")
        quota.reserve_build_slot(job.build_id)
        jobs.transition(job.build_id, BuildStatus.QUEUED, "Queued for E2E Gradle build")
        jobs.transition(job.build_id, BuildStatus.BUILDING, "Extracting into ephemeral sandbox")

        sandbox = tmp_root / "sandbox"
        safe_extract_zip(sample_zip, sandbox)
        project_dir = sandbox / info.project_root if info.project_root else sandbox

        gradlew = project_dir / "gradlew"
        if not gradlew.exists():
            print("ERROR: Expected gradlew inside sample project.")
            return 1
        os.chmod(gradlew, 0o755)

        gradle_task = info.recommended_task or ":app:assembleDebug"
        print(f"[4/6] Running actual Gradle compilation: ./gradlew {gradle_task} --no-daemon")
        env = os.environ.copy()
        if "ANDROID_SDK_ROOT" not in env and Path("/opt/android/sdk").exists():
            env["ANDROID_SDK_ROOT"] = "/opt/android/sdk"

        proc = subprocess.run(
            [str(gradlew), gradle_task, "--no-daemon", "--stacktrace"],
            cwd=str(project_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if proc.returncode != 0:
            print("ERROR: Gradle compilation failed!")
            print(proc.stdout[-2000:])
            print(proc.stderr[-2000:])
            jobs.transition(job.build_id, BuildStatus.FAILED, "Gradle build failed")
            return 1
        print("      Gradle compilation succeeded!")

        print("[5/6] Locating and validating generated Debug APK...")
        apk_candidates = sorted(project_dir.rglob("build/outputs/apk/debug/*.apk"))
        if not apk_candidates:
            print("ERROR: No Debug APK found in build/outputs/apk/debug/")
            return 1

        built_apk = apk_candidates[0]
        apk_bytes = built_apk.read_bytes()
        saved_path, sha256 = storage.save_apk_bytes(job.build_id, built_apk.name, apk_bytes)

        with zipfile.ZipFile(saved_path, "r") as zf:
            entries = set(zf.namelist())
            assert "AndroidManifest.xml" in entries, "Missing AndroidManifest.xml in APK"
            assert any(e.endswith(".dex") for e in entries), "Missing classes.dex in APK"

        jobs.attach_artifact(
            job.build_id,
            ApkArtifactInfo(
                filename=built_apk.name,
                size_bytes=len(apk_bytes),
                sha256=sha256,
                package_name=info.package_name,
                version_name=info.version_name,
            ),
        )
        jobs.transition(job.build_id, BuildStatus.SUCCESS, "Real Debug APK compiled and verified.")

        final_job = jobs.get_job(job.build_id, owner_hash=owner)
        assert final_job.status == BuildStatus.SUCCESS
        assert final_job.artifact is not None
        print(
            f"[6/6] E2E SUCCESS! Verified real Debug APK:\n"
            f"      File:    {final_job.artifact.filename}\n"
            f"      Size:    {final_job.artifact.size_bytes} bytes\n"
            f"      Package: {final_job.artifact.package_name}\n"
            f"      SHA-256: {final_job.artifact.sha256[:16]}...\n"
            f"      Status:  {final_job.status.value}"
        )
        jobs.delete_job(job.build_id, owner_hash=owner)
        assert storage.get_apk_path(job.build_id, built_apk.name) is None
        print("      Cleanup verified: temporary files removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Comprehensive pure-Python unit test suite for ZIP2APK backend core logic.

Runs directly with `python3 -m unittest discover -s tests -p "test_security_*.py" -v`
without requiring external packages.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.schemas import ApkArtifactInfo, BuildStatus
from app.security.auth import (
    derive_owner_hash,
    sanitize_filename,
    validate_build_id,
    validate_gradle_module,
    verify_api_key,
)
from app.security.log_sanitizer import redact_secrets
from app.security.rate_limiter import SlidingWindowRateLimiter
from app.services.job_manager import (
    InvalidStateTransitionError,
    JobAccessDeniedError,
    JobManager,
)
from app.services.project_detector import detect_android_project
from app.services.quota_guard import QuotaExceededError, QuotaGuard
from app.services.zip_processor import ZipValidationError, safe_extract_zip, validate_zip_archive
from app.storage.local_storage import LocalJobStorage, StorageError


def _write_zip(path: Path, files: dict[str, str | bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            data = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, data)
    return path


class TestZipSecurityAndValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_rejects_empty_file(self) -> None:
        p = self.root / "empty.zip"
        p.write_bytes(b"")
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "EMPTY_ZIP")

    def test_rejects_non_zip_file(self) -> None:
        p = self.root / "fake.zip"
        p.write_text("not a zip archive", encoding="utf-8")
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "INVALID_FORMAT")

    def test_rejects_corrupted_zip(self) -> None:
        p = self.root / "corrupt.zip"
        p.write_bytes(b"PK\x03\x04corrupted_garbage_data")
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "CORRUPTED_ZIP")

    def test_rejects_path_traversal_zip_slip(self) -> None:
        p = _write_zip(self.root / "slip.zip", {"../../etc/passwd": "root:x:0:0"})
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "PATH_TRAVERSAL")

    def test_rejects_absolute_path(self) -> None:
        p = _write_zip(self.root / "abs.zip", {"/tmp/evil.sh": "echo pwned"})
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "PATH_TRAVERSAL")

    def test_rejects_symlink_entry(self) -> None:
        p = self.root / "symlink.zip"
        with zipfile.ZipFile(p, "w") as zf:
            zi = zipfile.ZipInfo("app/evil_link")
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, "/etc/passwd")
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p)
        self.assertEqual(ctx.exception.code, "SYMLINK_REJECTED")

    def test_rejects_zip_bomb_by_ratio(self) -> None:
        p = self.root / "bomb.zip"
        # 5 MB of zeros compresses to ~5 KB (> 500x ratio)
        _write_zip(p, {"zeros.txt": b"\x00" * (5 * 1024 * 1024)})
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p, max_compression_ratio=100.0)
        self.assertEqual(ctx.exception.code, "ZIP_BOMB_RATIO")

    def test_rejects_max_file_count(self) -> None:
        p = _write_zip(self.root / "many.zip", {f"f{i}.txt": "x" for i in range(15)})
        with self.assertRaises(ZipValidationError) as ctx:
            validate_zip_archive(p, max_files=10)
        self.assertEqual(ctx.exception.code, "TOO_MANY_FILES")

    def test_safe_extract_confines_files(self) -> None:
        p = _write_zip(self.root / "ok.zip", {"proj/settings.gradle.kts": 'rootProject.name = "Demo"'})
        summary = validate_zip_archive(p)
        self.assertEqual(summary.file_count, 1)
        out = safe_extract_zip(p, self.root / "out")
        self.assertTrue((out / "proj" / "settings.gradle.kts").exists())


class TestAndroidProjectDetection(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_detects_kotlin_dsl_project_with_enclosing_folder(self) -> None:
        z = _write_zip(
            self.root / "kotlin_app.zip",
            {
                "MyDemoApp/settings.gradle.kts": 'rootProject.name = "MyDemoApp"\ninclude(":app")',
                "MyDemoApp/build.gradle.kts": "// root",
                "MyDemoApp/gradlew": "#!/bin/sh",
                "MyDemoApp/gradle/wrapper/gradle-wrapper.properties": "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.7-bin.zip",
                "MyDemoApp/app/build.gradle.kts": '''
                    plugins { id("com.android.application") }
                    android {
                        namespace = "com.demo.hello"
                        compileSdk = 35
                        defaultConfig {
                            applicationId = "com.demo.hello"
                            minSdk = 24
                            versionName = "1.2.0"
                        }
                    }
                ''',
                "MyDemoApp/app/src/main/AndroidManifest.xml": '<manifest />',
                "MyDemoApp/app/src/main/java/com/demo/hello/MainActivity.kt": "class MainActivity",
            },
        )
        summary = validate_zip_archive(z)
        info = detect_android_project(z, summary)
        self.assertTrue(info.is_valid_android)
        self.assertEqual(info.project_root, "MyDemoApp")
        self.assertEqual(info.project_name, "MyDemoApp")
        self.assertEqual(info.dsl_type, "kotlin_dsl")
        self.assertIn("Kotlin", info.languages)
        self.assertEqual(info.selected_module, ":app")
        self.assertEqual(info.recommended_task, ":app:assembleDebug")
        self.assertEqual(info.gradle_version, "8.7")
        self.assertEqual(info.recommended_jdk, 17)
        self.assertEqual(info.package_name, "com.demo.hello")
        self.assertEqual(info.version_name, "1.2.0")
        self.assertTrue(info.has_gradle_wrapper)

    def test_detects_java_groovy_multi_module_non_app_name(self) -> None:
        z = _write_zip(
            self.root / "multi.zip",
            {
                "workspace/nested/settings.gradle": "rootProject.name = 'ShopApp'\ninclude ':core', ':mobile'",
                "workspace/nested/build.gradle": "// root",
                "workspace/nested/core/build.gradle": "apply plugin: 'com.android.library'",
                "workspace/nested/mobile/build.gradle": """
                    plugins { id 'com.android.application' }
                    android {
                        compileSdkVersion 34
                        defaultConfig {
                            applicationId 'com.shop.mobile'
                            minSdkVersion 24
                            versionName '2.0'
                        }
                    }
                """,
                "workspace/nested/mobile/src/main/AndroidManifest.xml": '<manifest package="com.shop.mobile" />',
                "workspace/nested/mobile/src/main/java/com/shop/MainActivity.java": "public class MainActivity {}",
            },
        )
        summary = validate_zip_archive(z)
        info = detect_android_project(z, summary)
        self.assertTrue(info.is_valid_android)
        self.assertEqual(info.project_root, "workspace/nested")
        self.assertEqual(info.dsl_type, "groovy_dsl")
        self.assertIn("Java", info.languages)
        self.assertTrue(info.is_multi_module)
        self.assertEqual(info.selected_module, ":mobile")
        self.assertEqual(info.recommended_task, ":mobile:assembleDebug")
        self.assertEqual(info.package_name, "com.shop.mobile")

    def test_rejects_unsupported_flutter_project_clearly(self) -> None:
        z = _write_zip(
            self.root / "flutter.zip",
            {
                "my_flutter/pubspec.yaml": "name: demo",
                "my_flutter/lib/main.dart": "void main() {}",
            },
        )
        summary = validate_zip_archive(z)
        info = detect_android_project(z, summary)
        self.assertFalse(info.is_valid_android)
        self.assertEqual(info.unsupported_framework, "Flutter")
        self.assertTrue(any("Flutter" in err for err in info.errors))


class TestSecurityQuotaAndJobLifecycle(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = LocalJobStorage(Path(self.tmp.name))
        self.quota = QuotaGuard(max_concurrent_builds=1, daily_build_limit=2, monthly_minutes_limit=12, estimated_minutes_per_build=6)
        self.jobs = JobManager(storage=self.storage, quota_guard=self.quota, job_ttl_seconds=60)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_auth_and_validators(self) -> None:
        self.assertTrue(verify_api_key("secret-key", "secret-key"))
        self.assertFalse(verify_api_key("wrong", "secret-key"))
        self.assertFalse(verify_api_key("secret-key", ""))
        self.assertTrue(validate_gradle_module(":app"))
        self.assertTrue(validate_gradle_module(":mobile:client"))
        self.assertFalse(validate_gradle_module(":app; rm -rf /"))
        self.assertFalse(validate_build_id("../../etc/passwd"))
        self.assertEqual(sanitize_filename("../../my app$.zip"), "my_app_.zip")

    def test_log_secret_redaction(self) -> None:
        raw = "Authorization: Bearer super_secret_token ghp_1234567890abcdefghij https://user:pass@example.com"
        clean = redact_secrets(raw)
        self.assertNotIn("super_secret_token", clean)
        self.assertNotIn("ghp_1234567890abcdefghij", clean)
        self.assertNotIn("pass@", clean)

    def test_rate_limiter_enforces_window(self) -> None:
        rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertEqual(rl.allow("client-1", now=100.0)[0], True)
        self.assertEqual(rl.allow("client-1", now=101.0)[0], True)
        allowed, retry = rl.allow("client-1", now=102.0)
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry, 1)
        self.assertEqual(rl.allow("client-1", now=161.0)[0], True)

    def test_quota_guard_enforces_concurrency_and_daily_limits(self) -> None:
        self.quota.reserve_build_slot("job-1")
        with self.assertRaises(QuotaExceededError) as ctx:
            self.quota.reserve_build_slot("job-2")
        self.assertEqual(ctx.exception.code, "CONCURRENCY_LIMIT")

        self.quota.release_build_slot("job-1")
        self.quota.reserve_build_slot("job-2")
        self.quota.release_build_slot("job-2")

        with self.assertRaises(QuotaExceededError) as ctx2:
            self.quota.reserve_build_slot("job-3")
        self.assertEqual(ctx2.exception.code, "DAILY_QUOTA_EXCEEDED")

    def test_job_state_machine_owner_isolation_and_expiration(self) -> None:
        z = _write_zip(
            Path(self.tmp.name) / "sample.zip",
            {
                "settings.gradle.kts": 'include(":app")',
                "app/build.gradle.kts": 'plugins { id("com.android.application") }',
                "app/src/main/AndroidManifest.xml": "<manifest/>",
            },
        )
        info = detect_android_project(z, validate_zip_archive(z))
        owner_a = derive_owner_hash("keyA", "phoneA")
        owner_b = derive_owner_hash("keyA", "phoneB")

        job = self.jobs.create_job(owner_a, "sample.zip", 1024, info)
        self.assertTrue(validate_build_id(job.build_id))
        self.assertEqual(job.status, BuildStatus.VALIDATING)

        # Cross-user access must fail
        with self.assertRaises(JobAccessDeniedError):
            self.jobs.get_job(job.build_id, owner_hash=owner_b)

        # Valid transitions
        self.jobs.transition(job.build_id, BuildStatus.QUEUED, "Queued")
        self.jobs.transition(job.build_id, BuildStatus.BUILDING, "Building")

        # Validate APK storage check rejects fake APK and accepts valid APK
        with self.assertRaises(StorageError):
            self.storage.save_apk_bytes(job.build_id, "fake.apk", b"not-an-apk")

        valid_apk_path = _write_zip(
            Path(self.tmp.name) / "valid.apk",
            {"AndroidManifest.xml": "<manifest/>", "classes.dex": b"dex"},
        )
        _, sha = self.storage.save_apk_bytes(job.build_id, "app-debug.apk", valid_apk_path.read_bytes())
        self.jobs.attach_artifact(job.build_id, ApkArtifactInfo(filename="app-debug.apk", size_bytes=100, sha256=sha))
        self.jobs.transition(job.build_id, BuildStatus.SUCCESS, "Done")

        # Invalid transition from SUCCESS -> BUILDING
        with self.assertRaises(InvalidStateTransitionError):
            self.jobs.transition(job.build_id, BuildStatus.BUILDING, "Nope")

        # Expiration cleanup
        expired = self.jobs.sweep_expired_jobs(now=time.time() + 120)
        self.assertEqual(expired, 1)
        self.assertEqual(self.jobs.get_job(job.build_id, owner_hash=owner_a).status, BuildStatus.EXPIRED)
        self.assertIsNone(self.storage.get_apk_path(job.build_id, "app-debug.apk"))


if __name__ == "__main__":
    unittest.main()

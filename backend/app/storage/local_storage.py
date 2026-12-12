"""Confined ephemeral filesystem storage for uploads and APK artifacts."""

from __future__ import annotations

import hashlib
import shutil
import zipfile
from pathlib import Path
from typing import Optional

from app.security.auth import validate_build_id


class StorageError(RuntimeError):
    pass


class LocalJobStorage:
    """Stores per-job ZIP uploads and retrieved APK artifacts strictly inside base_dir."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _job_dir(self, build_id: str) -> Path:
        if not validate_build_id(build_id):
            raise StorageError("Invalid build identifier.")
        target = (self.base_dir / build_id).resolve()
        if not target.is_relative_to(self.base_dir):
            raise StorageError("Path confinement violation.")
        return target

    def save_upload_bytes(self, build_id: str, data: bytes) -> Path:
        job_dir = self._job_dir(build_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        zip_path = (job_dir / "source.zip").resolve()
        if not zip_path.is_relative_to(job_dir):
            raise StorageError("Path confinement violation.")
        zip_path.write_bytes(data)
        return zip_path

    def get_upload_path(self, build_id: str) -> Optional[Path]:
        zip_path = (self._job_dir(build_id) / "source.zip").resolve()
        if zip_path.exists() and zip_path.is_file():
            return zip_path
        return None

    def save_apk_bytes(self, build_id: str, apk_filename: str, data: bytes) -> tuple[Path, str]:
        """Validate APK integrity (must be a valid ZIP with AndroidManifest.xml) and save."""
        job_dir = self._job_dir(build_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(apk_filename).name
        if not safe_name.endswith(".apk"):
            safe_name = f"{safe_name}.apk"
        apk_path = (job_dir / safe_name).resolve()
        if not apk_path.is_relative_to(job_dir):
            raise StorageError("Path confinement violation.")

        apk_path.write_bytes(data)
        if not self.validate_apk_file(apk_path):
            apk_path.unlink(missing_ok=True)
            raise StorageError("Generated artifact failed APK validation (missing AndroidManifest.xml or corrupted archive).")

        digest = hashlib.sha256(data).hexdigest()
        return apk_path, digest

    @staticmethod
    def validate_apk_file(apk_path: Path) -> bool:
        """Verify an APK file is a valid ZIP containing AndroidManifest.xml."""
        if not apk_path.exists() or apk_path.stat().st_size == 0:
            return False
        try:
            with zipfile.ZipFile(apk_path, "r") as zf:
                names = set(zf.namelist())
                if "AndroidManifest.xml" not in names:
                    return False
                return zf.testzip() is None
        except zipfile.BadZipFile:
            return False

    def get_apk_path(self, build_id: str, apk_filename: str) -> Optional[Path]:
        job_dir = self._job_dir(build_id)
        safe_name = Path(apk_filename).name
        apk_path = (job_dir / safe_name).resolve()
        if not apk_path.is_relative_to(job_dir):
            return None
        if apk_path.exists() and apk_path.is_file():
            return apk_path
        return None

    def cleanup_job(self, build_id: str) -> None:
        try:
            job_dir = self._job_dir(build_id)
        except StorageError:
            return
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)

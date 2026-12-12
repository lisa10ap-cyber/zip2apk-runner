"""Reliable build job state machine with owner isolation and automatic expiration."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Optional

from app.models.schemas import (
    VALID_STATE_TRANSITIONS,
    ApkArtifactInfo,
    BuildJob,
    BuildStatus,
    DetectedProjectInfo,
)
from app.security.auth import generate_worker_token, validate_build_id
from app.security.log_sanitizer import redact_secrets, sanitize_log_lines
from app.services.quota_guard import QuotaGuard
from app.storage.local_storage import LocalJobStorage


class JobNotFoundError(KeyError):
    pass


class JobAccessDeniedError(PermissionError):
    pass


class InvalidStateTransitionError(RuntimeError):
    pass


class JobManager:
    """Thread-safe build job lifecycle manager."""

    def __init__(
        self,
        storage: LocalJobStorage,
        quota_guard: QuotaGuard,
        job_ttl_seconds: int = 86400,
    ) -> None:
        self.storage = storage
        self.quota_guard = quota_guard
        self.job_ttl_seconds = job_ttl_seconds
        self._jobs: dict[str, BuildJob] = {}
        self._lock = threading.Lock()

    def create_job(
        self,
        owner_hash: str,
        original_filename: str,
        upload_size_bytes: int,
        project_info: DetectedProjectInfo,
    ) -> BuildJob:
        now = time.time()
        build_id = str(uuid.uuid4())
        status = BuildStatus.VALIDATING if project_info.is_valid_android else BuildStatus.FAILED
        message = (
            f"Android project validated ({project_info.selected_module}). Ready to build."
            if project_info.is_valid_android
            else "; ".join(project_info.errors) or "Project validation failed."
        )
        job = BuildJob(
            build_id=build_id,
            owner_hash=owner_hash,
            original_filename=original_filename,
            upload_size_bytes=upload_size_bytes,
            status=status,
            message=message,
            project_info=project_info,
            created_at=now,
            updated_at=now,
            expires_at=now + self.job_ttl_seconds,
            selected_module=project_info.selected_module,
            gradle_task=project_info.recommended_task,
            error_code=None if project_info.is_valid_android else "INVALID_PROJECT",
            download_token=generate_worker_token(),
            logs=[
                f"[ZIP2APK] Uploaded '{original_filename}' ({upload_size_bytes} bytes).",
                f"[ZIP2APK] Detected root: '{project_info.project_root or '.'}', DSL: {project_info.dsl_type}, JDK: {project_info.recommended_jdk}.",
            ],
        )
        for warning in project_info.warnings:
            job.logs.append(f"[WARN] {warning}")
        for error in project_info.errors:
            job.logs.append(f"[ERROR] {error}")

        with self._lock:
            self._jobs[build_id] = job
        return job

    def get_job(self, build_id: str, owner_hash: Optional[str] = None) -> BuildJob:
        if not validate_build_id(build_id):
            raise JobNotFoundError("Invalid build ID format.")
        with self._lock:
            job = self._jobs.get(build_id)
            if job is None:
                raise JobNotFoundError(f"Build job '{build_id}' not found.")
            if owner_hash is not None and job.owner_hash != owner_hash:
                raise JobAccessDeniedError("You do not have permission to access this build job.")
            self._check_expiration_locked(job, time.time())
            return job

    def _check_expiration_locked(self, job: BuildJob, now: float) -> None:
        if now >= job.expires_at and job.status != BuildStatus.EXPIRED:
            job.status = BuildStatus.EXPIRED
            job.message = "Build job and temporary artifacts have expired and were cleaned up."
            job.updated_at = now
            job.download_token = None
            self.quota_guard.release_build_slot(job.build_id)
            self.storage.cleanup_job(job.build_id)

    def transition(
        self,
        build_id: str,
        new_status: BuildStatus,
        message: str,
        error_code: Optional[str] = None,
    ) -> BuildJob:
        with self._lock:
            job = self._jobs.get(build_id)
            if job is None:
                raise JobNotFoundError(f"Build job '{build_id}' not found.")
            if job.status != new_status and new_status not in VALID_STATE_TRANSITIONS.get(job.status, set()):
                raise InvalidStateTransitionError(
                    f"Cannot transition build '{build_id}' from {job.status.value} to {new_status.value}."
                )
            job.status = new_status
            job.message = redact_secrets(message)
            job.updated_at = time.time()
            if error_code is not None:
                job.error_code = error_code
            job.logs.append(f"[STATE:{new_status.value}] {job.message}")
            if new_status in (
                BuildStatus.SUCCESS,
                BuildStatus.FAILED,
                BuildStatus.CANCELLED,
                BuildStatus.EXPIRED,
            ):
                self.quota_guard.release_build_slot(build_id)
                if new_status != BuildStatus.SUCCESS:
                    job.download_token = None
            return job

    def append_logs(self, build_id: str, lines: list[str]) -> None:
        with self._lock:
            job = self._jobs.get(build_id)
            if job is None:
                return
            job.logs.extend(sanitize_log_lines(lines))
            job.logs = job.logs[-2000:]
            job.updated_at = time.time()

    def set_github_run(self, build_id: str, run_id: int, run_url: Optional[str] = None) -> None:
        with self._lock:
            job = self._jobs.get(build_id)
            if job is None:
                return
            job.github_run_id = run_id
            if run_url:
                job.github_run_url = run_url
            job.updated_at = time.time()

    def attach_artifact(self, build_id: str, artifact: ApkArtifactInfo) -> None:
        with self._lock:
            job = self._jobs.get(build_id)
            if job is None:
                return
            job.artifact = artifact
            job.updated_at = time.time()

    def delete_job(self, build_id: str, owner_hash: str) -> bool:
        job = self.get_job(build_id, owner_hash=owner_hash)
        with self._lock:
            if job.status in (BuildStatus.QUEUED, BuildStatus.BUILDING):
                job.status = BuildStatus.CANCELLED
                job.message = "Build cancelled and temporary data deleted by user."
            self.quota_guard.release_build_slot(build_id)
            self.storage.cleanup_job(build_id)
            self._jobs.pop(build_id, None)
        return True

    def sweep_expired_jobs(self, now: Optional[float] = None) -> int:
        ts = now if now is not None else time.time()
        expired_count = 0
        with self._lock:
            for job in list(self._jobs.values()):
                if ts >= job.expires_at and job.status != BuildStatus.EXPIRED:
                    self._check_expiration_locked(job, ts)
                    expired_count += 1
        return expired_count

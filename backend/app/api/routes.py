"""REST API routes for ZIP2APK mobile client and ephemeral cloud build worker."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import Settings
from app.models.schemas import ApkArtifactInfo, BuildStatus
from app.security.auth import (
    derive_owner_hash,
    extract_bearer_or_header_key,
    sanitize_filename,
    validate_build_id,
    validate_gradle_module,
    verify_api_key,
    verify_worker_token,
)
from app.security.rate_limiter import SlidingWindowRateLimiter
from app.services.job_manager import (
    InvalidStateTransitionError,
    JobAccessDeniedError,
    JobManager,
    JobNotFoundError,
)
from app.services.project_detector import detect_android_project
from app.services.quota_guard import QuotaExceededError, QuotaGuard
from app.services.zip_processor import ZipValidationError, validate_zip_archive
from app.storage.local_storage import LocalJobStorage, StorageError
from app.workers.github_actions import GitHubActionsError, GitHubActionsWorker


class StartBuildRequest(BaseModel):
    build_id: str = Field(..., description="Unique build job UUID returned by /api/v1/upload")
    module: Optional[str] = Field(
        default=None,
        description="Optional Android application Gradle module override (e.g., ':app')",
    )
    build_variant: str = Field(
        default="debug",
        description="Build variant. Version 1 supports 'debug' only.",
    )


class WorkerCallbackRequest(BaseModel):
    status: BuildStatus
    message: str = Field(..., max_length=500)
    logs: list[str] = Field(default_factory=list)
    github_run_id: Optional[int] = None
    github_run_url: Optional[str] = None
    apk_filename: Optional[str] = None
    package_name: Optional[str] = None
    version_name: Optional[str] = None
    error_code: Optional[str] = None


def create_api_router(
    settings: Settings,
    storage: LocalJobStorage,
    quota_guard: QuotaGuard,
    job_manager: JobManager,
    gh_worker: GitHubActionsWorker,
    rate_limiter: SlidingWindowRateLimiter,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["ZIP2APK"])

    def require_auth(
        request: Request,
        authorization: Optional[str] = Header(default=None),
        x_api_key: Optional[str] = Header(default=None),
        x_client_id: Optional[str] = Header(default=None),
    ) -> str:
        client_host = request.client.host if request.client else "unknown"
        allowed, retry_after = rate_limiter.allow(client_host)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please slow down.",
                headers={"Retry-After": str(retry_after)},
            )

        provided_key = extract_bearer_or_header_key(authorization, x_api_key)
        if not verify_api_key(provided_key, settings.api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API key. Configure ZIP2APK_API_KEY on server and app settings.",
            )
        return derive_owner_hash(provided_key or "", x_client_id)

    @router.get("/health")
    async def health_check() -> dict:
        job_manager.sweep_expired_jobs()
        return {
            "status": "ok",
            "service": "ZIP2APK Backend",
            "version": "1.0.0",
            "github_runner_configured": settings.github_configured,
            "release_builds_enabled": False,
            "quota": quota_guard.snapshot().to_dict(),
            "limits": {
                "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
                "max_extracted_mb": settings.max_extracted_bytes // (1024 * 1024),
                "max_files": settings.max_files,
                "job_ttl_hours": settings.job_ttl_seconds // 3600,
            },
        }

    @router.get("/auth/verify")
    async def verify_auth(owner_hash: str = Depends(require_auth)) -> dict:
        return {
            "authenticated": True,
            "owner_scope": owner_hash[:8],
            "github_runner_configured": settings.github_configured,
            "public_url_configured": bool(settings.public_base_url),
            "ready_for_cloud_builds": bool(settings.github_configured and settings.public_base_url),
            "quota": quota_guard.snapshot().to_dict(),
        }

    @router.post("/upload", status_code=status.HTTP_201_CREATED)
    async def upload_project_zip(
        file: UploadFile = File(...),
        owner_hash: str = Depends(require_auth),
    ) -> dict:
        job_manager.sweep_expired_jobs()

        safe_name = sanitize_filename(file.filename or "project.zip")
        if not safe_name.lower().endswith(".zip"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "INVALID_FORMAT", "message": "Only .zip archives are accepted."},
            )

        # Read with strict byte ceiling (+1 byte to detect oversize without OOM)
        raw_bytes = await file.read(settings.max_upload_bytes + 1)
        if len(raw_bytes) > settings.max_upload_bytes:
            limit_mb = settings.max_upload_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail={
                    "code": "UPLOAD_TOO_LARGE",
                    "message": f"File exceeds the {limit_mb} MB zero-budget upload limit.",
                },
            )

        # Validate using a temporary UUID directory before registering job
        import uuid

        temp_id = str(uuid.uuid4())
        try:
            temp_zip = storage.save_upload_bytes(temp_id, raw_bytes)
            summary = validate_zip_archive(
                temp_zip,
                max_upload_bytes=settings.max_upload_bytes,
                max_extracted_bytes=settings.max_extracted_bytes,
                max_files=settings.max_files,
                max_compression_ratio=settings.max_compression_ratio,
            )
            project_info = detect_android_project(
                temp_zip,
                summary=summary,
                fallback_name=safe_name.removesuffix(".zip"),
            )
        except ZipValidationError as exc:
            storage.cleanup_job(temp_id)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        finally:
            await file.close()

        job = job_manager.create_job(
            owner_hash=owner_hash,
            original_filename=safe_name,
            upload_size_bytes=len(raw_bytes),
            project_info=project_info,
        )

        # Move validated archive under the assigned build_id
        try:
            storage.save_upload_bytes(job.build_id, raw_bytes)
        finally:
            storage.cleanup_job(temp_id)

        return job.to_status_dict()

    @router.post("/build")
    async def start_build(
        payload: StartBuildRequest,
        owner_hash: str = Depends(require_auth),
    ) -> dict:
        if not validate_build_id(payload.build_id):
            raise HTTPException(status_code=400, detail="Invalid build_id format.")

        if payload.build_variant.lower() != "debug":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "RELEASE_NOT_ENABLED",
                    "message": "Release APK signing is disabled in Version 1 to protect your private signing key. Use 'debug'.",
                },
            )

        try:
            job = job_manager.get_job(payload.build_id, owner_hash=owner_hash)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if job.status == BuildStatus.EXPIRED:
            raise HTTPException(status_code=410, detail="This build job has expired. Please upload the ZIP again.")

        if not job.project_info.is_valid_android:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "INVALID_PROJECT",
                    "message": "; ".join(job.project_info.errors) or "Uploaded project is not a supported Android Gradle project.",
                },
            )

        if payload.module:
            if not validate_gradle_module(payload.module):
                raise HTTPException(status_code=400, detail="Invalid Gradle module name format.")
            if payload.module not in job.project_info.application_modules:
                raise HTTPException(
                    status_code=400,
                    detail=f"Module '{payload.module}' is not among detected application modules: {job.project_info.application_modules}.",
                )
            job.selected_module = payload.module
            job.gradle_task = f"{payload.module}:assembleDebug"

        try:
            quota_guard.reserve_build_slot(job.build_id)
        except QuotaExceededError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"code": exc.code, "message": exc.message},
            ) from exc

        try:
            job_manager.transition(
                job.build_id,
                BuildStatus.QUEUED,
                "Dispatching isolated Android Gradle build to GitHub Actions runner...",
            )
            await gh_worker.dispatch_build(job)
            job_manager.append_logs(
                job.build_id,
                [f"[RUNNER] Workflow '{settings.github_workflow_file}' dispatched for task '{job.gradle_task}'."],
            )
        except (GitHubActionsError, InvalidStateTransitionError) as exc:
            quota_guard.release_build_slot(job.build_id)
            code = getattr(exc, "code", "DISPATCH_ERROR")
            msg = getattr(exc, "message", str(exc))
            job_manager.transition(job.build_id, BuildStatus.FAILED, msg, error_code=code)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"code": code, "message": msg},
            ) from exc

        return job.to_status_dict()

    @router.get("/build/{build_id}/status")
    async def get_build_status(
        build_id: str,
        owner_hash: str = Depends(require_auth),
    ) -> dict:
        try:
            job = job_manager.get_job(build_id, owner_hash=owner_hash)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        # Refresh active jobs against GitHub Actions if configured
        if job.status in (BuildStatus.QUEUED, BuildStatus.BUILDING) and settings.github_configured:
            new_status, new_msg, run_id = await gh_worker.sync_run_status(job)
            if run_id:
                job_manager.set_github_run(build_id, run_id)
            if new_status and new_status != job.status:
                if new_status == BuildStatus.SUCCESS and run_id and job.artifact is None:
                    fetched = await gh_worker.fetch_apk_from_run_artifacts(run_id, build_id)
                    if fetched:
                        apk_name, apk_bytes = fetched
                        try:
                            _, sha = storage.save_apk_bytes(build_id, apk_name, apk_bytes)
                            job_manager.attach_artifact(
                                build_id,
                                ApkArtifactInfo(
                                    filename=apk_name,
                                    size_bytes=len(apk_bytes),
                                    sha256=sha,
                                    package_name=job.project_info.package_name,
                                    version_name=job.project_info.version_name,
                                    build_timestamp=datetime.now(timezone.utc).isoformat(),
                                ),
                            )
                        except StorageError as exc:
                            job_manager.transition(
                                build_id,
                                BuildStatus.FAILED,
                                str(exc),
                                error_code="INVALID_APK_ARTIFACT",
                            )
                            return job.to_status_dict()
                    else:
                        job_manager.transition(
                            build_id,
                            BuildStatus.FAILED,
                            "Build finished on runner but no valid APK artifact was found.",
                            error_code="APK_NOT_FOUND",
                        )
                        return job.to_status_dict()
                try:
                    job_manager.transition(build_id, new_status, new_msg or job.message)
                except InvalidStateTransitionError:
                    pass

        return job.to_status_dict()

    @router.get("/build/{build_id}/logs")
    async def get_build_logs(
        build_id: str,
        owner_hash: str = Depends(require_auth),
    ) -> dict:
        try:
            job = job_manager.get_job(build_id, owner_hash=owner_hash)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        return {
            "build_id": job.build_id,
            "status": job.status.value,
            "line_count": len(job.logs),
            "logs": job.logs,
        }

    @router.get("/build/{build_id}/download")
    async def download_apk(
        build_id: str,
        owner_hash: str = Depends(require_auth),
    ):
        try:
            job = job_manager.get_job(build_id, owner_hash=owner_hash)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if job.status == BuildStatus.EXPIRED:
            raise HTTPException(status_code=410, detail="APK artifact has expired and was deleted.")
        if job.status != BuildStatus.SUCCESS or not job.artifact:
            raise HTTPException(status_code=409, detail="APK is not ready for download yet.")

        apk_path = storage.get_apk_path(build_id, job.artifact.filename)
        if not apk_path:
            raise HTTPException(status_code=404, detail="APK file no longer available on server.")

        return FileResponse(
            path=str(apk_path),
            media_type="application/vnd.android.package-archive",
            filename=job.artifact.filename,
            headers={"X-APK-SHA256": job.artifact.sha256},
        )

    @router.delete("/build/{build_id}")
    async def delete_build(
        build_id: str,
        owner_hash: str = Depends(require_auth),
    ) -> dict:
        try:
            job_manager.delete_job(build_id, owner_hash=owner_hash)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"build_id": build_id, "deleted": True}

    # --- Scoped Ephemeral Cloud Runner Endpoints (per-job token auth) ---

    @router.get("/worker/{build_id}/source")
    async def worker_fetch_source(
        build_id: str,
        x_worker_token: Optional[str] = Header(default=None),
    ):
        try:
            job = job_manager.get_job(build_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if not verify_worker_token(x_worker_token, job.download_token):
            raise HTTPException(status_code=403, detail="Invalid worker token.")

        zip_path = storage.get_upload_path(build_id)
        if not zip_path:
            raise HTTPException(status_code=404, detail="Source archive not found.")

        return FileResponse(
            path=str(zip_path),
            media_type="application/zip",
            filename="source.zip",
        )

    @router.post("/worker/{build_id}/callback")
    async def worker_status_callback(
        build_id: str,
        payload: WorkerCallbackRequest,
        x_worker_token: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            job = job_manager.get_job(build_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if not verify_worker_token(x_worker_token, job.download_token):
            raise HTTPException(status_code=403, detail="Invalid worker token.")

        if payload.github_run_id:
            job_manager.set_github_run(build_id, payload.github_run_id, payload.github_run_url)
        if payload.logs:
            job_manager.append_logs(build_id, payload.logs)

        if payload.status != job.status:
            try:
                job_manager.transition(
                    build_id,
                    payload.status,
                    payload.message,
                    error_code=payload.error_code,
                )
            except InvalidStateTransitionError:
                pass
        return {"accepted": True}

    return router

"""Data models, build state machine enums, and Pydantic API schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class BuildStatus(str, Enum):
    UPLOADING = "UPLOADING"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    BUILDING = "BUILDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


VALID_STATE_TRANSITIONS: dict[BuildStatus, set[BuildStatus]] = {
    BuildStatus.UPLOADING: {BuildStatus.VALIDATING, BuildStatus.FAILED, BuildStatus.CANCELLED},
    BuildStatus.VALIDATING: {BuildStatus.QUEUED, BuildStatus.FAILED, BuildStatus.CANCELLED, BuildStatus.EXPIRED},
    BuildStatus.QUEUED: {BuildStatus.BUILDING, BuildStatus.FAILED, BuildStatus.CANCELLED, BuildStatus.EXPIRED},
    BuildStatus.BUILDING: {BuildStatus.SUCCESS, BuildStatus.FAILED, BuildStatus.CANCELLED, BuildStatus.EXPIRED},
    BuildStatus.SUCCESS: {BuildStatus.EXPIRED},
    BuildStatus.FAILED: {BuildStatus.QUEUED, BuildStatus.EXPIRED},
    BuildStatus.EXPIRED: set(),
    BuildStatus.CANCELLED: {BuildStatus.QUEUED, BuildStatus.EXPIRED},
}

# Stage-based honest progress indicators (never fabricated compilation percentages)
STAGE_PROGRESS_MAP: dict[BuildStatus, int] = {
    BuildStatus.UPLOADING: 10,
    BuildStatus.VALIDATING: 20,
    BuildStatus.QUEUED: 35,
    BuildStatus.BUILDING: 65,
    BuildStatus.SUCCESS: 100,
    BuildStatus.FAILED: 100,
    BuildStatus.EXPIRED: 0,
    BuildStatus.CANCELLED: 0,
}


@dataclass
class DetectedProjectInfo:
    is_valid_android: bool
    project_root: str
    project_name: str
    dsl_type: str  # "kotlin_dsl", "groovy_dsl", "mixed", "unknown"
    languages: list[str] = field(default_factory=list)
    application_modules: list[str] = field(default_factory=list)
    selected_module: Optional[str] = None
    recommended_task: Optional[str] = None
    has_gradle_wrapper: bool = False
    gradle_version: Optional[str] = None
    recommended_jdk: int = 17
    is_multi_module: bool = False
    package_name: Optional[str] = None
    version_name: Optional[str] = None
    min_sdk: Optional[int] = None
    compile_sdk: Optional[int] = None
    file_count: int = 0
    total_uncompressed_bytes: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unsupported_framework: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "is_valid_android": self.is_valid_android,
            "project_root": self.project_root,
            "project_name": self.project_name,
            "dsl_type": self.dsl_type,
            "languages": self.languages,
            "application_modules": self.application_modules,
            "selected_module": self.selected_module,
            "recommended_task": self.recommended_task,
            "has_gradle_wrapper": self.has_gradle_wrapper,
            "gradle_version": self.gradle_version,
            "recommended_jdk": self.recommended_jdk,
            "is_multi_module": self.is_multi_module,
            "package_name": self.package_name,
            "version_name": self.version_name,
            "min_sdk": self.min_sdk,
            "compile_sdk": self.compile_sdk,
            "file_count": self.file_count,
            "total_uncompressed_bytes": self.total_uncompressed_bytes,
            "warnings": self.warnings,
            "errors": self.errors,
            "unsupported_framework": self.unsupported_framework,
        }


@dataclass
class ApkArtifactInfo:
    filename: str
    size_bytes: int
    sha256: str
    package_name: Optional[str] = None
    version_name: Optional[str] = None
    build_timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    github_artifact_id: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "filename": self.filename,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "package_name": self.package_name,
            "version_name": self.version_name,
            "build_timestamp": self.build_timestamp,
        }


@dataclass
class BuildJob:
    build_id: str
    owner_hash: str
    original_filename: str
    upload_size_bytes: int
    status: BuildStatus
    message: str
    project_info: DetectedProjectInfo
    created_at: float
    updated_at: float
    expires_at: float
    github_run_id: Optional[int] = None
    github_run_url: Optional[str] = None
    selected_module: Optional[str] = None
    gradle_task: Optional[str] = None
    build_variant: str = "debug"
    logs: list[str] = field(default_factory=list)
    artifact: Optional[ApkArtifactInfo] = None
    error_code: Optional[str] = None
    download_token: Optional[str] = None  # One-time/scoped token for worker fetch

    @property
    def progress(self) -> int:
        return STAGE_PROGRESS_MAP.get(self.status, 0)

    def to_status_dict(self) -> dict:
        return {
            "build_id": self.build_id,
            "status": self.status.value,
            "progress": self.progress,
            "message": self.message,
            "original_filename": self.original_filename,
            "upload_size_bytes": self.upload_size_bytes,
            "selected_module": self.selected_module or self.project_info.selected_module,
            "gradle_task": self.gradle_task or self.project_info.recommended_task,
            "build_variant": self.build_variant,
            "created_at": datetime.fromtimestamp(self.created_at, tz=timezone.utc).isoformat(),
            "updated_at": datetime.fromtimestamp(self.updated_at, tz=timezone.utc).isoformat(),
            "expires_at": datetime.fromtimestamp(self.expires_at, tz=timezone.utc).isoformat(),
            "error_code": self.error_code,
            "project_info": self.project_info.to_dict(),
            "artifact": self.artifact.to_dict() if self.artifact else None,
        }

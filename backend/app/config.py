"""Centralized configuration for the ZIP2APK FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded strictly from environment variables."""

    api_key: str
    public_base_url: str
    allowed_origins: tuple[str, ...]
    storage_dir: Path

    # GitHub Actions integration
    github_token: str
    github_repo_owner: str
    github_repo_name: str
    github_workflow_file: str
    github_ref: str
    github_api_base: str

    # Security & ZIP limits
    max_upload_bytes: int
    max_extracted_bytes: int
    max_files: int
    max_compression_ratio: float

    # Zero-budget quota guards
    max_concurrent_builds: int
    daily_build_limit: int
    monthly_build_minutes_limit: int
    estimated_minutes_per_build: int
    job_ttl_seconds: int
    artifact_ttl_seconds: int
    rate_limit_per_minute: int

    @property
    def github_configured(self) -> bool:
        return bool(
            self.github_token
            and self.github_repo_owner
            and self.github_repo_name
            and self.github_workflow_file
        )


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def load_settings() -> Settings:
    origins_raw = os.getenv("ZIP2APK_ALLOWED_ORIGINS", "")
    origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip())

    storage_dir = Path(os.getenv("ZIP2APK_STORAGE_DIR", "/tmp/zip2apk_data")).resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        api_key=os.getenv("ZIP2APK_API_KEY", "").strip(),
        public_base_url=os.getenv("ZIP2APK_PUBLIC_BASE_URL", "").strip().rstrip("/"),
        allowed_origins=origins,
        storage_dir=storage_dir,
        github_token=os.getenv("GITHUB_TOKEN", "").strip(),
        github_repo_owner=os.getenv("GITHUB_REPO_OWNER", "").strip(),
        github_repo_name=os.getenv("GITHUB_REPO_NAME", "").strip(),
        github_workflow_file=os.getenv("GITHUB_WORKFLOW_FILE", "android-build.yml").strip(),
        github_ref=os.getenv("GITHUB_REF", "main").strip(),
        github_api_base=os.getenv("GITHUB_API_BASE", "https://api.github.com").rstrip("/"),
        max_upload_bytes=_int_env("ZIP2APK_MAX_UPLOAD_MB", 50) * 1024 * 1024,
        max_extracted_bytes=_int_env("ZIP2APK_MAX_EXTRACTED_MB", 200) * 1024 * 1024,
        max_files=_int_env("ZIP2APK_MAX_FILES", 4000),
        max_compression_ratio=float(os.getenv("ZIP2APK_MAX_COMPRESSION_RATIO", "100.0")),
        max_concurrent_builds=_int_env("ZIP2APK_MAX_CONCURRENT_BUILDS", 2),
        daily_build_limit=_int_env("ZIP2APK_DAILY_BUILD_LIMIT", 20),
        monthly_build_minutes_limit=_int_env("ZIP2APK_MONTHLY_BUILD_MINUTES_LIMIT", 1800),
        estimated_minutes_per_build=_int_env("ZIP2APK_ESTIMATED_MIN_PER_BUILD", 6),
        job_ttl_seconds=_int_env("ZIP2APK_JOB_TTL_HOURS", 24) * 3600,
        artifact_ttl_seconds=_int_env("ZIP2APK_ARTIFACT_TTL_HOURS", 24) * 3600,
        rate_limit_per_minute=_int_env("ZIP2APK_RATE_LIMIT_PER_MIN", 30),
    )

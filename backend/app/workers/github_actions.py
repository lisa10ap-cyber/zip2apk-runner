"""GitHub Actions cloud build dispatcher, status monitor, and APK artifact retriever.

Security model:
- Uses a least-privilege fine-grained PAT scoped strictly to a dedicated runner repo.
- Never embeds user build scripts in the trusted repository.
- Passes only a short-lived single-job fetch token so the ephemeral runner downloads
  the validated ZIP directly over HTTPS and compiles inside an isolated VM.
- Respects GitHub Actions free-tier quotas and surfaces rate/billing limits clearly.
"""

from __future__ import annotations

import io
import zipfile
from typing import Optional

import httpx

from app.config import Settings
from app.models.schemas import ApkArtifactInfo, BuildJob, BuildStatus
from app.security.log_sanitizer import redact_secrets


class GitHubActionsError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class GitHubActionsWorker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.settings.github_token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ZIP2APK-Backend/1.0",
        }

    def _repo_url(self, suffix: str) -> str:
        return (
            f"{self.settings.github_api_base}/repos/"
            f"{self.settings.github_repo_owner}/{self.settings.github_repo_name}/{suffix.lstrip('/')}"
        )

    async def dispatch_build(self, job: BuildJob) -> None:
        """Trigger GitHub Actions workflow_dispatch for an isolated Android build."""
        if not self.settings.github_configured:
            raise GitHubActionsError(
                "GITHUB_NOT_CONFIGURED",
                "GitHub Actions cloud runner is not configured on the backend. "
                "Set GITHUB_TOKEN, GITHUB_REPO_OWNER, and GITHUB_REPO_NAME environment variables.",
            )

        if not self.settings.public_base_url:
            raise GitHubActionsError(
                "PUBLIC_URL_NOT_CONFIGURED",
                "ZIP2APK_PUBLIC_BASE_URL must be set to an HTTPS backend URL so the cloud runner can fetch the ZIP.",
            )

        url = self._repo_url(f"actions/workflows/{self.settings.github_workflow_file}/dispatches")
        payload = {
            "ref": self.settings.github_ref,
            "inputs": {
                "build_id": job.build_id,
                "source_url": f"{self.settings.public_base_url}/api/v1/worker/{job.build_id}/source",
                "callback_url": f"{self.settings.public_base_url}/api/v1/worker/{job.build_id}/callback",
                "worker_token": job.download_token or "",
                "project_root": job.project_info.project_root or ".",
                "gradle_task": job.gradle_task or job.project_info.recommended_task or "assembleDebug",
                "jdk_version": str(job.project_info.recommended_jdk),
            },
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=self._headers(), json=payload)

        if resp.status_code == 204:
            return
        if resp.status_code in (403, 429):
            body = redact_secrets(resp.text[:300])
            if "spending limit" in body.lower() or "quota" in body.lower() or "billing" in body.lower():
                raise GitHubActionsError(
                    "GITHUB_QUOTA_EXHAUSTED",
                    "GitHub Actions free-tier runner quota is currently exhausted. "
                    "Build paused safely without enabling billing.",
                )
            raise GitHubActionsError(
                "GITHUB_PERMISSION_OR_RATE_LIMIT",
                f"GitHub Actions rejected dispatch (HTTP {resp.status_code}): {body}",
            )
        raise GitHubActionsError(
            "GITHUB_DISPATCH_FAILED",
            f"Failed to trigger GitHub Actions build (HTTP {resp.status_code}): {redact_secrets(resp.text[:300])}",
        )

    async def find_run_for_build(self, build_id: str) -> Optional[dict]:
        """Locate the workflow run matching build_id via run display title."""
        if not self.settings.github_configured:
            return None
        url = self._repo_url(
            f"actions/workflows/{self.settings.github_workflow_file}/runs?event=workflow_dispatch&per_page=15"
        )
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=self._headers())
        if resp.status_code != 200:
            return None
        runs = resp.json().get("workflow_runs", [])
        for run in runs:
            title = str(run.get("display_title", ""))
            name = str(run.get("name", ""))
            if build_id in title or build_id in name:
                return run
        return None

    async def sync_run_status(self, job: BuildJob) -> tuple[Optional[BuildStatus], Optional[str], Optional[int]]:
        """Query GitHub Actions API to refresh live run state."""
        if not self.settings.github_configured:
            return None, None, None

        run_data: Optional[dict] = None
        async with httpx.AsyncClient(timeout=20.0) as client:
            if job.github_run_id:
                resp = await client.get(
                    self._repo_url(f"actions/runs/{job.github_run_id}"),
                    headers=self._headers(),
                )
                if resp.status_code == 200:
                    run_data = resp.json()
            else:
                run_data = await self.find_run_for_build(job.build_id)

        if not run_data:
            return None, None, None

        run_id = int(run_data["id"])
        gh_status = run_data.get("status")
        gh_conclusion = run_data.get("conclusion")

        if gh_status in ("queued", "waiting", "requested", "pending"):
            return BuildStatus.QUEUED, "Waiting for free GitHub-hosted Android build runner...", run_id
        if gh_status == "in_progress":
            return BuildStatus.BUILDING, "Compiling Android project with Gradle on cloud runner...", run_id
        if gh_status == "completed":
            if gh_conclusion == "success":
                return BuildStatus.SUCCESS, "APK compiled successfully on cloud runner.", run_id
            if gh_conclusion == "cancelled":
                return BuildStatus.CANCELLED, "Cloud build run was cancelled.", run_id
            if gh_conclusion == "timed_out":
                return BuildStatus.FAILED, "Cloud build exceeded the 20-minute safety timeout.", run_id
            return BuildStatus.FAILED, f"Cloud Gradle build failed ({gh_conclusion or 'error'}).", run_id

        return None, None, run_id

    async def fetch_apk_from_run_artifacts(self, run_id: int, build_id: str) -> Optional[tuple[str, bytes]]:
        """Download the GitHub Actions artifact ZIP for build_id and extract the .apk payload."""
        if not self.settings.github_configured:
            return None

        artifacts_url = self._repo_url(f"actions/runs/{run_id}/artifacts")
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            list_resp = await client.get(artifacts_url, headers=self._headers())
            if list_resp.status_code != 200:
                return None
            artifacts = list_resp.json().get("artifacts", [])
            target = None
            for art in artifacts:
                if art.get("expired"):
                    continue
                if build_id in str(art.get("name", "")) or "apk" in str(art.get("name", "")).lower():
                    target = art
                    break
            if not target:
                return None

            dl_url = target.get("archive_download_url")
            if not dl_url:
                return None
            dl_resp = await client.get(dl_url, headers=self._headers())
            if dl_resp.status_code != 200:
                return None

        # Extract the first .apk inside the GitHub artifact zip bundle in memory
        with zipfile.ZipFile(io.BytesIO(dl_resp.content), "r") as zf:
            for info in zf.infolist():
                if not info.is_dir() and info.filename.lower().endswith(".apk"):
                    apk_name = info.filename.split("/")[-1]
                    return apk_name, zf.read(info)
        return None

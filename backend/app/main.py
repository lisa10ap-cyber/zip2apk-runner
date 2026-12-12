"""FastAPI application factory and entry point for ZIP2APK backend."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import create_api_router
from app.config import Settings, load_settings
from app.security.rate_limiter import SlidingWindowRateLimiter
from app.services.job_manager import JobManager
from app.services.quota_guard import QuotaGuard
from app.storage.local_storage import LocalJobStorage
from app.workers.github_actions import GitHubActionsWorker


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    storage = LocalJobStorage(cfg.storage_dir)
    quota_guard = QuotaGuard(
        max_concurrent_builds=cfg.max_concurrent_builds,
        daily_build_limit=cfg.daily_build_limit,
        monthly_minutes_limit=cfg.monthly_build_minutes_limit,
        estimated_minutes_per_build=cfg.estimated_minutes_per_build,
    )
    job_manager = JobManager(
        storage=storage,
        quota_guard=quota_guard,
        job_ttl_seconds=cfg.job_ttl_seconds,
    )
    gh_worker = GitHubActionsWorker(cfg)
    rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.rate_limit_per_minute,
        window_seconds=60,
    )

    app = FastAPI(
        title="ZIP2APK Build API",
        version="1.0.0",
        description="Zero-budget automatic Android source-code ZIP-to-APK builder backend.",
    )

    # Never use wildcard CORS on authenticated APIs
    if cfg.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.allowed_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Client-Id"],
        )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(
        create_api_router(
            settings=cfg,
            storage=storage,
            quota_guard=quota_guard,
            job_manager=job_manager,
            gh_worker=gh_worker,
            rate_limiter=rate_limiter,
        )
    )

    # Expose internals on app.state for testability
    app.state.settings = cfg
    app.state.storage = storage
    app.state.quota_guard = quota_guard
    app.state.job_manager = job_manager
    return app


app = create_app()

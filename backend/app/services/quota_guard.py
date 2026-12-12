"""Zero-budget free-tier quota enforcement for ZIP2APK builds."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone


class QuotaExceededError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class QuotaSnapshot:
    active_builds: int
    max_concurrent_builds: int
    daily_builds_used: int
    daily_build_limit: int
    monthly_minutes_estimated: int
    monthly_minutes_limit: int

    def to_dict(self) -> dict:
        return {
            "active_builds": self.active_builds,
            "max_concurrent_builds": self.max_concurrent_builds,
            "daily_builds_used": self.daily_builds_used,
            "daily_build_limit": self.daily_build_limit,
            "monthly_minutes_estimated": self.monthly_minutes_estimated,
            "monthly_minutes_limit": self.monthly_minutes_limit,
            "remaining_daily_builds": max(0, self.daily_build_limit - self.daily_builds_used),
            "remaining_monthly_minutes": max(
                0, self.monthly_minutes_limit - self.monthly_minutes_estimated
            ),
        }


class QuotaGuard:
    """Tracks concurrency, daily builds, and estimated GitHub Actions free-tier minutes."""

    def __init__(
        self,
        max_concurrent_builds: int = 2,
        daily_build_limit: int = 20,
        monthly_minutes_limit: int = 1800,
        estimated_minutes_per_build: int = 6,
    ) -> None:
        self.max_concurrent_builds = max(1, max_concurrent_builds)
        self.daily_build_limit = max(1, daily_build_limit)
        self.monthly_minutes_limit = max(10, monthly_minutes_limit)
        self.estimated_minutes_per_build = max(1, estimated_minutes_per_build)

        self._lock = threading.Lock()
        self._active_build_ids: set[str] = set()
        self._day_key = self._current_day_key()
        self._month_key = self._current_month_key()
        self._daily_builds = 0
        self._monthly_minutes = 0

    @staticmethod
    def _current_day_key() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _current_month_key() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _rollover_if_needed(self) -> None:
        day = self._current_day_key()
        month = self._current_month_key()
        if day != self._day_key:
            self._day_key = day
            self._daily_builds = 0
        if month != self._month_key:
            self._month_key = month
            self._monthly_minutes = 0

    def reserve_build_slot(self, build_id: str) -> None:
        """Reserve a zero-budget build slot or raise QuotaExceededError safely."""
        with self._lock:
            self._rollover_if_needed()

            if build_id in self._active_build_ids:
                return

            if len(self._active_build_ids) >= self.max_concurrent_builds:
                raise QuotaExceededError(
                    "CONCURRENCY_LIMIT",
                    f"Maximum concurrent free builds ({self.max_concurrent_builds}) already running. "
                    "Please wait for an active build to finish.",
                )

            if self._daily_builds >= self.daily_build_limit:
                raise QuotaExceededError(
                    "DAILY_QUOTA_EXCEEDED",
                    f"Daily zero-budget build limit ({self.daily_build_limit} builds/day) reached. "
                    "Existing APKs remain downloadable until expiry; new builds resume tomorrow (UTC).",
                )

            if self._monthly_minutes + self.estimated_minutes_per_build > self.monthly_minutes_limit:
                raise QuotaExceededError(
                    "MONTHLY_QUOTA_EXCEEDED",
                    f"Monthly free GitHub Actions minute budget ({self.monthly_minutes_limit} min) reached. "
                    "New builds are paused safely so no paid charges are incurred.",
                )

            self._active_build_ids.add(build_id)
            self._daily_builds += 1
            self._monthly_minutes += self.estimated_minutes_per_build

    def release_build_slot(self, build_id: str) -> None:
        with self._lock:
            self._active_build_ids.discard(build_id)

    def snapshot(self) -> QuotaSnapshot:
        with self._lock:
            self._rollover_if_needed()
            return QuotaSnapshot(
                active_builds=len(self._active_build_ids),
                max_concurrent_builds=self.max_concurrent_builds,
                daily_builds_used=self._daily_builds,
                daily_build_limit=self.daily_build_limit,
                monthly_minutes_estimated=self._monthly_minutes,
                monthly_minutes_limit=self.monthly_minutes_limit,
            )

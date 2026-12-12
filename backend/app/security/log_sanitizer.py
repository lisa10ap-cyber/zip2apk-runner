"""Sanitize build and system logs so credentials are never leaked to clients."""

from __future__ import annotations

import re

_SECRET_PATTERNS = [
    re.compile(r"(ghp_[A-Za-z0-9_]{16,})"),
    re.compile(r"(github_pat_[A-Za-z0-9_]{16,})"),
    re.compile(r"(gho_[A-Za-z0-9_]{16,})"),
    re.compile(r"(ghs_[A-Za-z0-9_]{16,})"),
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s\"']+"),
    re.compile(r"(?i)(x-api-key:\s*)[^\s\"']+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/]+=*"),
    re.compile(r"(?i)(https?://)([^:\s/@]+):([^@\s/]+)@"),
]


def redact_secrets(text: str) -> str:
    if not text:
        return ""
    sanitized = text
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 3:
            sanitized = pattern.sub(r"\1[REDACTED]:[REDACTED]@", sanitized)
        elif pattern.groups == 2:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        else:
            sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized


def sanitize_log_lines(lines: list[str], max_lines: int = 2000) -> list[str]:
    trimmed = lines[-max_lines:]
    return [redact_secrets(line) for line in trimmed]

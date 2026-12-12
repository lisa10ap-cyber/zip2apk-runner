"""API authentication, input validators, and per-owner isolation helpers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Optional

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
GRADLE_MODULE_RE = re.compile(r"^:[A-Za-z][A-Za-z0-9_-]{0,40}(:[A-Za-z][A-Za-z0-9_-]{0,40}){0,3}$")


def validate_build_id(build_id: str) -> bool:
    """Strictly validate UUIDv4 build identifiers to block path traversal."""
    return bool(build_id and UUID_RE.match(build_id))


def validate_gradle_module(module_path: str) -> bool:
    """Strictly validate Gradle module identifiers (e.g., ':app', ':mobile:client')."""
    return bool(module_path and GRADLE_MODULE_RE.match(module_path))


def sanitize_filename(filename: str) -> str:
    """Strip directory components and dangerous characters from uploaded filenames."""
    base = filename.replace("\\", "/").split("/")[-1].strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:120] or "project.zip"


def verify_api_key(provided_key: Optional[str], configured_key: str) -> bool:
    """Constant-time API key comparison. Fails closed if server key is unset."""
    if not configured_key or not provided_key:
        return False
    return hmac.compare_digest(provided_key.strip(), configured_key.strip())


def extract_bearer_or_header_key(
    authorization: Optional[str], x_api_key: Optional[str]
) -> Optional[str]:
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    if x_api_key:
        return x_api_key.strip()
    return None


def derive_owner_hash(api_key: str, client_id: Optional[str] = None) -> str:
    """Derive a non-reversible owner fingerprint so jobs are isolated per caller."""
    material = f"{api_key.strip()}::{(client_id or 'default').strip()}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:32]


def generate_worker_token() -> str:
    """Generate a high-entropy single-job token for the ephemeral cloud runner."""
    return secrets.token_urlsafe(32)


def verify_worker_token(provided: Optional[str], expected: Optional[str]) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())

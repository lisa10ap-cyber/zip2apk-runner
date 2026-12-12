"""Secure ZIP archive validation and confined extraction engine.

Defends against:
- Corrupted or non-ZIP files
- Empty archives
- Path traversal (Zip Slip) including Windows/POSIX separators and drive letters
- Symlink entries pointing outside the sandbox
- ZIP bombs (compression ratio, total uncompressed bytes, and file count limits)
"""

from __future__ import annotations

import posixpath
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path

ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


class ZipValidationError(ValueError):
    """Raised when an uploaded archive fails integrity or security validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ZipInspectionSummary:
    file_count: int
    total_uncompressed_bytes: int
    total_compressed_bytes: int
    entries: list[str]


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    unix_mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(unix_mode)


def _validate_entry_name(raw_name: str) -> str:
    if "\x00" in raw_name:
        raise ZipValidationError(
            "PATH_TRAVERSAL",
            "Archive contains a null byte in a file path and was rejected.",
        )

    normalized_sep = raw_name.replace("\\", "/")
    if normalized_sep.startswith("/") or normalized_sep.startswith("//"):
        raise ZipValidationError(
            "PATH_TRAVERSAL",
            f"Archive contains an absolute path '{raw_name}' and was rejected.",
        )

    # Reject Windows drive letters like C:/...
    if len(normalized_sep) >= 2 and normalized_sep[1] == ":" and normalized_sep[0].isalpha():
        raise ZipValidationError(
            "PATH_TRAVERSAL",
            f"Archive contains a drive-qualified path '{raw_name}' and was rejected.",
        )

    parts = [p for p in normalized_sep.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ZipValidationError(
            "PATH_TRAVERSAL",
            f"Archive contains path traversal segment '..' in '{raw_name}'.",
        )

    cleaned = posixpath.normpath(normalized_sep)
    if cleaned.startswith("..") or cleaned.startswith("/"):
        raise ZipValidationError(
            "PATH_TRAVERSAL",
            f"Archive path '{raw_name}' escapes the target directory.",
        )
    return normalized_sep


def validate_zip_archive(
    zip_path: Path,
    max_upload_bytes: int = 50 * 1024 * 1024,
    max_extracted_bytes: int = 200 * 1024 * 1024,
    max_files: int = 4000,
    max_compression_ratio: float = 100.0,
) -> ZipInspectionSummary:
    """Inspect a ZIP archive without extracting it to disk."""
    if not zip_path.exists() or not zip_path.is_file():
        raise ZipValidationError("FILE_NOT_FOUND", "Uploaded archive file could not be found.")

    archive_size = zip_path.stat().st_size
    if archive_size == 0:
        raise ZipValidationError("EMPTY_ZIP", "Uploaded ZIP file is empty (0 bytes).")
    if archive_size > max_upload_bytes:
        limit_mb = max_upload_bytes // (1024 * 1024)
        raise ZipValidationError(
            "UPLOAD_TOO_LARGE",
            f"Uploaded ZIP exceeds the {limit_mb} MB zero-budget size limit.",
        )

    with zip_path.open("rb") as fh:
        magic = fh.read(4)
    if not magic.startswith(ZIP_MAGIC_PREFIXES):
        raise ZipValidationError(
            "INVALID_FORMAT",
            "File is not a valid ZIP archive (missing ZIP header signature).",
        )

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise ZipValidationError("EMPTY_ZIP", "ZIP archive contains no files.")

            file_count = 0
            total_uncompressed = 0
            total_compressed = 0
            entries: list[str] = []

            for info in infos:
                safe_name = _validate_entry_name(info.filename)

                if _is_symlink(info):
                    raise ZipValidationError(
                        "SYMLINK_REJECTED",
                        f"Archive contains a symbolic link '{info.filename}', which is not permitted.",
                    )

                if info.flag_bits & 0x1:
                    raise ZipValidationError(
                        "ENCRYPTED_ZIP",
                        "Password-protected/encrypted ZIP archives are not supported.",
                    )

                if info.is_dir():
                    continue

                file_count += 1
                if file_count > max_files:
                    raise ZipValidationError(
                        "TOO_MANY_FILES",
                        f"Archive exceeds maximum allowed file count ({max_files} files).",
                    )

                total_uncompressed += info.file_size
                total_compressed += info.compress_size

                if total_uncompressed > max_extracted_bytes:
                    limit_mb = max_extracted_bytes // (1024 * 1024)
                    raise ZipValidationError(
                        "ZIP_BOMB_SIZE",
                        f"Extracted size exceeds the {limit_mb} MB safety limit.",
                    )

                # Guard against high-ratio single-entry zip bombs (> 1 MB uncompressed)
                if info.file_size > 1_048_576:
                    denom = max(info.compress_size, 1)
                    ratio = info.file_size / denom
                    if ratio > max_compression_ratio:
                        raise ZipValidationError(
                            "ZIP_BOMB_RATIO",
                            f"Suspicious compression ratio ({ratio:.1f}x) detected in '{info.filename}'.",
                        )

                entries.append(safe_name)

            if file_count == 0:
                raise ZipValidationError("EMPTY_ZIP", "ZIP archive contains only empty folders.")

            # Verify CRC integrity of archive entries
            bad_file = zf.testzip()
            if bad_file is not None:
                raise ZipValidationError(
                    "CORRUPTED_ZIP",
                    f"Archive integrity check failed: corrupted entry '{bad_file}'.",
                )

            return ZipInspectionSummary(
                file_count=file_count,
                total_uncompressed_bytes=total_uncompressed,
                total_compressed_bytes=total_compressed,
                entries=entries,
            )

    except zipfile.BadZipFile as exc:
        raise ZipValidationError(
            "CORRUPTED_ZIP",
            "Uploaded file is corrupted or not a valid ZIP archive.",
        ) from exc


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    max_extracted_bytes: int = 200 * 1024 * 1024,
    max_files: int = 4000,
) -> Path:
    """Safely extract a pre-validated ZIP strictly inside dest_dir, streaming byte limits."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    bytes_written = 0
    files_extracted = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            safe_rel = _validate_entry_name(info.filename)
            if _is_symlink(info):
                raise ZipValidationError("SYMLINK_REJECTED", "Symlinks are not allowed.")
            if info.is_dir():
                continue

            files_extracted += 1
            if files_extracted > max_files:
                raise ZipValidationError("TOO_MANY_FILES", "Maximum file count exceeded during extraction.")

            target_path = (dest_resolved / safe_rel).resolve()
            if not target_path.is_relative_to(dest_resolved):
                raise ZipValidationError(
                    "PATH_TRAVERSAL",
                    f"Extraction path '{info.filename}' escaped sandbox directory.",
                )

            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target_path.open("wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    bytes_written += len(chunk)
                    if bytes_written > max_extracted_bytes:
                        raise ZipValidationError(
                            "ZIP_BOMB_SIZE",
                            "Extracted data exceeded maximum byte limit during streaming.",
                        )
                    dst.write(chunk)

    return dest_resolved

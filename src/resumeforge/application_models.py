"""Shared models, constants, and low-level utilities for application history."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

APPLICATION_STATUSES = {
    "draft",
    "preparing",
    "submitted",
    "interviewing",
    "offer",
    "accepted",
    "rejected",
    "withdrawn",
    "closed",
}

APPLICATION_ID_PATTERN = re.compile(r"APP-[0-9]{4}-[0-9]{4}")
JOB_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
EVENT_TYPE_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,39}")

APPLICATION_SCHEMA_VERSION = "1.0"
LOCK_TIMEOUT_SECONDS = 10.0
LOCK_RETRY_SECONDS = 0.05

CAREER_RECORD_TYPES = {
    "employment",
    "achievement",
    "education",
    "certification",
    "skill",
    "project",
    "volunteer",
}


class ApplicationHistoryError(Exception):
    """Raised when an application history operation cannot be completed."""


def _now() -> str:
    """Return a UTC timestamp without fractional seconds."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _sha256_bytes(content: bytes) -> str:
    """Calculate a SHA-256 digest for bytes."""
    return hashlib.sha256(content).hexdigest()


def _sha256_file(path: Path) -> str:
    """Calculate a SHA-256 digest for a file."""
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _safe_job_id(job_id: str) -> str:
    """Reject job IDs that could escape workspace directories."""
    if not isinstance(job_id, str) or not JOB_ID_PATTERN.fullmatch(job_id):
        raise ApplicationHistoryError("Invalid job ID.")

    return job_id


def _safe_application_id(application_id: str) -> str:
    """Validate the stable application identifier."""
    if not isinstance(application_id, str) or not APPLICATION_ID_PATTERN.fullmatch(application_id):
        raise ApplicationHistoryError("Invalid application ID.")

    return application_id


def _workspace_root(root: str | Path | None) -> Path:
    """Resolve the workspace root."""
    if root is not None:
        return Path(root).expanduser().resolve()

    return Path.cwd().resolve()


def _applications_directory(root: Path) -> Path:
    return root / "applications"


def _application_directory(root: Path, application_id: str) -> Path:
    safe_id = _safe_application_id(application_id)
    return _applications_directory(root) / safe_id


def _application_path(root: Path, application_id: str) -> Path:
    return _application_directory(root, application_id) / "application.yaml"


def _events_path(root: Path, application_id: str) -> Path:
    return _application_directory(root, application_id) / "events.jsonl"


def _load_yaml_mapping(path: Path, description: str) -> dict[str, Any]:
    """Load a YAML mapping and provide consistent errors."""
    if not path.is_file():
        raise ApplicationHistoryError(f"{description} not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ApplicationHistoryError(f"Unable to read {description}: {error}") from error

    if not isinstance(document, dict):
        raise ApplicationHistoryError(f"{description} must contain a YAML mapping.")

    return document


def _write_yaml_atomic(path: Path, document: dict[str, Any]) -> None:
    """Write YAML through a temporary file and atomic replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            yaml.safe_dump(
                document,
                handle,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            )
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_path, path)

    except (OSError, yaml.YAMLError) as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

        raise ApplicationHistoryError(f"Unable to write {path}: {error}") from error


def _write_application(
    root: Path,
    application_id: str,
    application: dict[str, Any],
) -> None:
    """Persist application metadata."""
    _write_yaml_atomic(
        _application_path(root, application_id),
        application,
    )


def _path_has_symlink(root: Path, path: Path) -> bool:
    """Check whether any path component below the root is a symlink."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    current = root

    if current.is_symlink():
        return True

    for part in relative.parts:
        current = current / part

        if current.is_symlink():
            return True

    return False


def _safe_manifest_relative_path(value: Any) -> PurePosixPath:
    """Validate a workspace-relative path stored in a snapshot manifest."""
    if not isinstance(value, str) or not value:
        raise ApplicationHistoryError("Snapshot manifest contains an invalid path.")

    relative = PurePosixPath(value)

    if relative.is_absolute() or ".." in relative.parts or "\\" in value or not relative.parts:
        raise ApplicationHistoryError(f"Unsafe path in snapshot manifest: {value!r}")

    return relative

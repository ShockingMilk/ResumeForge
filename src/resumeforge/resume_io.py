"""Shared workspace and file operations for ResumeForge workflows."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from resumeforge.resume_errors import ResumeGenerationError


def project_root(root: str | Path | None) -> Path:
    """Resolve the workspace root without requiring a specific CLI context."""

    return Path(root).expanduser().resolve() if root is not None else Path.cwd().resolve()


def now() -> str:
    """Return a UTC timestamp without fractional seconds."""

    return datetime.now(UTC).replace(microsecond=0).isoformat()


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping from disk."""

    if not path.is_file():
        raise ResumeGenerationError(f"File not found: {path}")

    try:
        with path.open("r", encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ResumeGenerationError(f"Could not read YAML file {path}: {exc}") from exc

    if not isinstance(document, dict):
        raise ResumeGenerationError(f"Expected a YAML mapping in {path}")

    return document


def write_yaml(
    path: Path,
    document: dict[str, Any],
    overwrite: bool = False,
) -> None:
    """Write a YAML mapping atomically."""

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise ResumeGenerationError(
            f"Refusing to overwrite existing file: {path}. "
            "Use --overwrite only when you intend to replace it."
        )

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    try:
        with temporary_path.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                document,
                handle,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            )

        temporary_path.replace(path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise ResumeGenerationError(f"Could not write {path}: {exc}") from exc


def write_bytes(path: Path, content: bytes) -> None:
    """Write output bytes through a temporary file before replacing the target."""

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise ResumeGenerationError(f"Could not write output file {path}: {exc}") from exc


# Backward-compatible private names used by existing modules.
_project_root = project_root
_now = now
_load_yaml = load_yaml
_write_yaml = write_yaml
_write_bytes = write_bytes

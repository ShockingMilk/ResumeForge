"""Workspace inspection and access services."""

from pathlib import Path
from typing import Any

from resumeforge.paths import resolve_project_root
from resumeforge.records import RECORD_TYPES


def get_workspace_status(root: str | Path | None = None) -> dict[str, Any]:
    """Return basic workspace status without creating or modifying files."""
    project_root = resolve_project_root(root)

    profile_path = project_root / "data" / "personal" / "profile.yaml"
    schemas_directory = project_root / "schemas"

    required_schemas = {f"{record_type}.schema.json" for record_type in RECORD_TYPES}

    missing_schemas = sorted(
        schema_name
        for schema_name in required_schemas
        if not (schemas_directory / schema_name).is_file()
    )

    profile_exists = profile_path.is_file()
    schemas_complete = not missing_schemas

    return {
        "root": project_root,
        "initialized": profile_exists and schemas_complete,
        "profile_exists": profile_exists,
        "schemas_complete": schemas_complete,
        "missing_schemas": missing_schemas,
    }


def require_initialized_workspace(
    root: str | Path | None = None,
) -> Path:
    """Resolve a workspace and reject it if initialization is incomplete."""
    status = get_workspace_status(root)

    if not status["initialized"]:
        problems = []

        if not status["profile_exists"]:
            problems.append("profile.yaml is missing")

        if not status["schemas_complete"]:
            missing = ", ".join(status["missing_schemas"])
            problems.append(f"required schemas are missing: {missing}")

        details = "; ".join(problems)

        raise ValueError(
            f"Workspace is not initialized at {status['root']}: {details}. "
            "Run 'resumeforge init' first."
        )

    return status["root"]

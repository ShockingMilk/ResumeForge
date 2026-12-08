"""Career record services shared by application interfaces."""

from copy import deepcopy
from pathlib import Path
from typing import Any

from resumeforge.record_store import (
    find_record,
    generate_record_id,
    load_records,
    save_record,
)
from resumeforge.records import RECORD_TYPES
from resumeforge.resume_io import write_yaml
from resumeforge.services.workspace import require_initialized_workspace


def list_career_records(
    root: str | Path,
    record_type: str | None = None,
) -> list[dict[str, Any]]:
    """Return career records with their types and source paths."""
    project_root = require_initialized_workspace(root)

    if record_type is not None and record_type not in RECORD_TYPES:
        raise ValueError(f"Unknown record type: {record_type}")

    records = load_records(project_root, record_type)

    return [
        {
            "record_type": current_type,
            "path": path,
            "record": record,
        }
        for current_type, path, record in records
    ]


def get_career_record(
    root: str | Path,
    record_id: str,
) -> dict[str, Any] | None:
    """Return one career record and its storage metadata."""
    project_root = require_initialized_workspace(root)

    result = find_record(project_root, record_id)

    if result is None:
        return None

    record_type, path, record = result

    return {
        "record_type": record_type,
        "path": path,
        "record": record,
    }


def create_career_record(
    root: str | Path,
    record_type: str,
    values: dict[str, Any],
) -> dict[str, Any]:
    """Create and save a career record from structured field values.

    Values are expected to already be converted to their appropriate Python
    types. The existing storage layer performs authoritative schema validation.
    """
    project_root = require_initialized_workspace(root)

    if record_type not in RECORD_TYPES:
        raise ValueError(f"Unknown record type: {record_type}")

    if not isinstance(values, dict):
        raise ValueError("Record values must be provided as a dictionary.")

    definition = RECORD_TYPES[record_type]
    allowed_fields = {field[0] for field in definition["fields"]}

    unexpected_fields = sorted(set(values) - allowed_fields)

    if unexpected_fields:
        raise ValueError(f"Unknown fields for {record_type}: {', '.join(unexpected_fields)}")

    record_id = generate_record_id(project_root, record_type)

    record: dict[str, Any] = {
        "schema_version": "1.0",
        "record_id": record_id,
    }

    for field in definition["fields"]:
        key = field[0]
        default = field[4]

        record[key] = deepcopy(values.get(key, default))

    if record_type == "employment" and record.get("current"):
        record["end_date"] = None

    record["verification_status"] = "unverified"
    record["privacy"] = "private"

    if record_type != "evidence":
        record["notes"] = ""

    path = save_record(project_root, record_type, record)

    return {
        "record_type": record_type,
        "path": path,
        "record": record,
    }


def set_skill_verification(
    root: str | Path,
    record_id: str,
    *,
    verified: bool,
) -> dict[str, Any]:
    """Explicitly confirm or unconfirm a skill using its existing status field."""
    project_root = require_initialized_workspace(root)

    if not isinstance(verified, bool):
        raise ValueError("Skill verification must be an explicit true or false decision.")

    result = get_career_record(project_root, record_id)

    if result is None:
        raise ValueError(f"Skill record not found: {record_id}")

    if result["record_type"] != "skill":
        raise ValueError(f"Record {record_id} is not a skill.")

    record = result["record"]
    record["verification_status"] = "user_confirmed" if verified else "unverified"
    write_yaml(result["path"], record, overwrite=True)

    result["record"] = record
    return result

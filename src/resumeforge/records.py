"""Record definitions and guided data entry."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from resumeforge.record_store import generate_record_id, save_record

RECORD_TYPES = {
    "employment": {
        "prefix": "EMP",
        "directory": "data/career/employment",
        "description": "Employment position",
        "fields": [
            ("employer", "Employer", "text", True, ""),
            ("job_title", "Job title", "text", True, ""),
            ("location", "Location", "text", False, ""),
            ("start_date", "Start date (YYYY-MM)", "date", True, ""),
            ("end_date", "End date (YYYY-MM)", "date", False, None),
            ("current", "Is this your current position? (yes/no)", "bool", False, False),
            ("hours_per_week", "Hours per week", "number", False, None),
            ("description", "Position description", "text", False, ""),
            ("responsibilities", "Responsibilities (comma-separated)", "list", False, []),
            ("accomplishment_ids", "Achievement IDs (comma-separated)", "list", False, []),
        ],
    },
    "achievement": {
        "prefix": "ACH",
        "directory": "data/career/achievements",
        "description": "Career achievement",
        "fields": [
            ("title", "Achievement title", "text", True, ""),
            ("summary", "Describe what you accomplished", "text", True, ""),
            ("start_date", "Start date (YYYY-MM)", "date", False, None),
            ("end_date", "End date (YYYY-MM)", "date", False, None),
            ("related_employment_id", "Related employment ID", "text", False, None),
            ("skills", "Skills involved (comma-separated)", "list", False, []),
            ("technologies", "Technologies involved (comma-separated)", "list", False, []),
            ("outcomes", "Results or outcomes (comma-separated)", "list", False, []),
            ("evidence_ids", "Evidence IDs (comma-separated)", "list", False, []),
        ],
    },
    "education": {
        "prefix": "EDU",
        "directory": "data/career/education",
        "description": "Education record",
        "fields": [
            ("institution", "Institution", "text", True, ""),
            ("credential", "Degree or credential", "text", True, ""),
            ("field_of_study", "Field of study", "text", False, ""),
            ("start_date", "Start date (YYYY-MM)", "date", False, None),
            ("end_date", "Completion date (YYYY-MM)", "date", False, None),
            (
                "completion_status",
                "Completion status (completed/in_progress/not_completed)",
                "choice",
                False,
                "completed",
                ["completed", "in_progress", "not_completed"],
            ),
            ("description", "Additional details", "text", False, ""),
        ],
    },
    "certification": {
        "prefix": "CERT",
        "directory": "data/career/certifications",
        "description": "Professional certification or credential",
        "fields": [
            ("name", "Certification name", "text", True, ""),
            ("issuer", "Issuing organization", "text", True, ""),
            ("issue_date", "Issue date (YYYY-MM)", "date", False, None),
            ("expiration_date", "Expiration date (YYYY-MM)", "date", False, None),
            ("credential_id", "Credential identifier", "text", False, ""),
            ("credential_url", "Credential URL", "text", False, ""),
            (
                "status",
                "Status (active/expired/in_progress/revoked)",
                "choice",
                False,
                "active",
                ["active", "expired", "in_progress", "revoked"],
            ),
        ],
    },
    "skill": {
        "prefix": "SKL",
        "directory": "data/career/skills",
        "description": "Professional or technical skill",
        "fields": [
            ("name", "Skill name", "text", True, ""),
            ("category", "Category (technical/administrative/leadership/etc.)", "text", False, ""),
            (
                "proficiency",
                "Proficiency (novice/beginner/intermediate/advanced/expert)",
                "choice",
                False,
                "intermediate",
                ["novice", "beginner", "intermediate", "advanced", "expert"],
            ),
            ("years_experience", "Years of experience", "number", False, None),
            ("last_used", "Last used (YYYY-MM)", "date", False, None),
            ("evidence_ids", "Evidence IDs (comma-separated)", "list", False, []),
        ],
    },
    "project": {
        "prefix": "PRJ",
        "directory": "data/career/projects",
        "description": "Professional or personal project",
        "fields": [
            ("name", "Project name", "text", True, ""),
            ("summary", "Project summary", "text", True, ""),
            ("role", "Your role", "text", False, ""),
            ("start_date", "Start date (YYYY-MM)", "date", False, None),
            ("end_date", "End date (YYYY-MM)", "date", False, None),
            ("technologies", "Technologies (comma-separated)", "list", False, []),
            ("skills", "Skills used (comma-separated)", "list", False, []),
            ("outcomes", "Results or outcomes (comma-separated)", "list", False, []),
            ("evidence_ids", "Evidence IDs (comma-separated)", "list", False, []),
            (
                "related_employment_ids",
                "Related employment IDs (comma-separated)",
                "list",
                False,
                [],
            ),
        ],
    },
    "volunteer": {
        "prefix": "VOL",
        "directory": "data/career/volunteer",
        "description": "Volunteer or community service experience",
        "fields": [
            ("organization", "Organization", "text", True, ""),
            ("role", "Role or position", "text", True, ""),
            ("start_date", "Start date (YYYY-MM)", "date", False, None),
            ("end_date", "End date (YYYY-MM)", "date", False, None),
            ("hours_per_week", "Hours per week", "number", False, None),
            ("description", "Description", "text", False, ""),
            ("responsibilities", "Responsibilities (comma-separated)", "list", False, []),
            ("accomplishment_ids", "Achievement IDs (comma-separated)", "list", False, []),
        ],
    },
    "evidence": {
        "prefix": "EVD",
        "directory": "data/evidence",
        "description": "Supporting evidence reference",
        "fields": [
            ("title", "Evidence title", "text", True, ""),
            (
                "evidence_type",
                "Type (document/certificate/link/project_record/other)",
                "choice",
                True,
                "other",
                ["document", "certificate", "link", "project_record", "other"],
            ),
            ("source_date", "Date of evidence (YYYY-MM)", "date", False, None),
            ("file_reference", "Local file reference (optional)", "text", False, ""),
            ("source_reference", "Source or public URL (optional)", "text", False, ""),
            ("supports_record_ids", "Supported record IDs (comma-separated)", "list", False, []),
            ("notes", "Notes", "text", False, ""),
        ],
    },
}


def _parse_value(
    kind: str,
    value: str,
    choices: list[str] | None = None,
) -> Any:
    """Convert interactive input to its stored value."""
    value = value.strip()

    if kind == "text":
        return value

    if kind == "date":
        if not value:
            return None

        import re

        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
            raise ValueError("Enter a date in YYYY-MM format.")

        return value

    if kind == "bool":
        normalized = value.lower()

        if normalized in ("yes", "y", "true"):
            return True
        if normalized in ("no", "n", "false"):
            return False

        raise ValueError("Enter yes or no.")

    if kind == "number":
        if not value:
            return None

        number = float(value)

        if number < 0:
            raise ValueError("Enter a non-negative number.")

        return number

    if kind == "list":
        if not value:
            return []

        return [item.strip() for item in value.split(",") if item.strip()]

    if kind == "choice":
        if choices is None:
            raise ValueError("Choice definitions are missing.")

        if value not in choices:
            raise ValueError(f"Choose one of: {', '.join(choices)}")

        return value

    raise ValueError(f"Unsupported field type: {kind}")


def _prompt_field(
    field: tuple,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> Any:
    """Prompt for one record field."""
    _key, label, kind, required, default, *extra = field
    choices = extra[0] if extra else None

    while True:
        suffix = f" [{default}]" if default not in ("", None, []) else ""
        raw = input_fn(f"{label}{suffix}: ")

        if not raw.strip():
            if required and default in ("", None, []):
                output_fn("This field is required.")
                continue

            return default

        try:
            return _parse_value(kind, raw, choices)
        except (ValueError, TypeError) as error:
            output_fn(str(error))


def create_record_interactively(
    root: Path,
    record_type: str,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Prompt for and save a new record."""
    if record_type not in RECORD_TYPES:
        raise ValueError(f"Unknown record type: {record_type}")

    definition = RECORD_TYPES[record_type]
    record_id = generate_record_id(root, record_type)

    output_fn(f"\nNew {definition['description']}")
    output_fn(f"Assigned ID: {record_id}")
    output_fn("Press Enter to accept optional defaults.\n")

    record: dict[str, Any] = {
        "schema_version": "1.0",
        "record_id": record_id,
    }

    for field in definition["fields"]:
        key = field[0]
        record[key] = _prompt_field(field, input_fn, output_fn)

    if record_type == "employment" and record["current"]:
        record["end_date"] = None

    record["verification_status"] = "unverified"
    record["privacy"] = "private"

    if record_type != "evidence":
        record["notes"] = ""

    save_record(root, record_type, record)
    output_fn(f"\nSaved {record_id}.")

    return record

"""YAML, JSON Schema, and career-record validation."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from resumeforge.record_store import load_records

SCHEMA_FILES = {
    "profile": "profile.schema.json",
    "employment": "employment.schema.json",
    "achievement": "achievement.schema.json",
    "education": "education.schema.json",
    "certification": "certification.schema.json",
    "skill": "skill.schema.json",
    "project": "project.schema.json",
    "volunteer": "volunteer.schema.json",
    "evidence": "evidence.schema.json",
}

DATE_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@dataclass
class ValidationIssue:
    """A validation problem associated with a file."""

    file: Path
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.message}"


def load_yaml(path: Path) -> Any:
    """Load YAML safely from disk."""
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def load_schema(schema_path: Path) -> dict[str, Any]:
    """Load a JSON Schema file."""
    with schema_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def validate_document(
    document_path: Path,
    schema_path: Path,
) -> list[ValidationIssue]:
    """Validate one YAML document against a JSON Schema."""
    try:
        document = load_yaml(document_path)
        schema = load_schema(schema_path)

        validator = jsonschema.Draft202012Validator(schema)
        errors = sorted(
            validator.iter_errors(document),
            key=lambda error: list(error.absolute_path),
        )

        return [
            ValidationIssue(
                file=document_path,
                message=(
                    f"{'.'.join(str(part) for part in error.absolute_path) or '<root>'}: "
                    f"{error.message}"
                ),
            )
            for error in errors
        ]

    except (
        OSError,
        yaml.YAMLError,
        json.JSONDecodeError,
        jsonschema.SchemaError,
    ) as error:
        return [
            ValidationIssue(
                file=document_path,
                message=str(error),
            )
        ]


def _check_date_order(
    record: dict[str, Any],
    path: Path,
    issues: list[ValidationIssue],
) -> None:
    """Check that date ranges are valid and chronologically ordered."""
    date_pairs = [
        ("start_date", "end_date"),
        ("issue_date", "expiration_date"),
    ]

    for start_field, end_field in date_pairs:
        start = record.get(start_field)
        end = record.get(end_field)

        if start is None or end is None:
            continue

        if not isinstance(start, str) or not isinstance(end, str):
            continue

        if DATE_PATTERN.fullmatch(start) and DATE_PATTERN.fullmatch(end):
            if end < start:
                issues.append(
                    ValidationIssue(
                        path,
                        f"{end_field} ({end}) is earlier than {start_field} ({start}).",
                    )
                )


def _check_references(
    records: list[tuple[str, Path, dict[str, Any]]],
    issues: list[ValidationIssue],
) -> None:
    """Validate references between career records."""
    known_ids: dict[str, str] = {}
    duplicates: set[str] = set()

    for _record_type, path, record in records:
        record_id = record.get("record_id")

        if not isinstance(record_id, str):
            continue

        if record_id in known_ids:
            duplicates.add(record_id)
            issues.append(
                ValidationIssue(
                    path,
                    f"Duplicate record ID {record_id}; also used by {known_ids[record_id]}.",
                )
            )
        else:
            known_ids[record_id] = str(path)

    for record_type, path, record in records:
        references: list[tuple[str, str | list[str]]] = []

        if record_type == "employment":
            references.append(("accomplishment_ids", record.get("accomplishment_ids", [])))

        elif record_type == "achievement":
            references.append(("related_employment_id", record.get("related_employment_id")))
            references.append(("evidence_ids", record.get("evidence_ids", [])))

        elif record_type == "skill":
            references.append(("evidence_ids", record.get("evidence_ids", [])))

        elif record_type == "project":
            references.append(("evidence_ids", record.get("evidence_ids", [])))
            references.append(("related_employment_ids", record.get("related_employment_ids", [])))

        elif record_type == "volunteer":
            references.append(("accomplishment_ids", record.get("accomplishment_ids", [])))

        elif record_type == "evidence":
            references.append(("supports_record_ids", record.get("supports_record_ids", [])))

        for field, value in references:
            if value is None:
                continue

            values = value if isinstance(value, list) else [value]

            for referenced_id in values:
                if not isinstance(referenced_id, str) or not referenced_id:
                    continue

                if referenced_id not in known_ids:
                    issues.append(
                        ValidationIssue(
                            path,
                            f"{field} references unknown record ID {referenced_id}.",
                        )
                    )


def validate_workspace(root: Path) -> list[ValidationIssue]:
    """Validate profile, career records, and cross-record references."""
    issues: list[ValidationIssue] = []
    schemas_dir = root / "schemas"

    profile_path = root / "data/personal/profile.yaml"

    if profile_path.exists():
        issues.extend(
            validate_document(
                profile_path,
                schemas_dir / SCHEMA_FILES["profile"],
            )
        )
    else:
        issues.append(
            ValidationIssue(
                profile_path,
                "Profile file is missing. Run 'resumeforge init'.",
            )
        )

    records: list[tuple[str, Path, dict[str, Any]]] = []

    try:
        records = load_records(root)
    except (OSError, yaml.YAMLError, ValueError) as error:
        issues.append(ValidationIssue(root, f"Unable to load career records: {error}"))

    for record_type, path, record in records:
        schema_name = SCHEMA_FILES.get(record_type)

        if schema_name is None:
            continue

        issues.extend(
            validate_document(
                path,
                schemas_dir / schema_name,
            )
        )

        _check_date_order(record, path, issues)

    _check_references(records, issues)

    return issues

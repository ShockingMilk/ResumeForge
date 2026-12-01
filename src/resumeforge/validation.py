"""YAML and JSON Schema validation."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import yaml


@dataclass
class ValidationIssue:
    """A validation problem associated with a file."""

    file: Path
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.message}"


SCHEMA_FILES = {
    "profile": "profile.schema.json",
    "employment": "employment.schema.json",
    "achievement": "achievement.schema.json",
}


def load_yaml(path: Path) -> Any:
    """Load YAML safely from disk."""
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def load_schema(schema_path: Path) -> dict[str, Any]:
    """Load a JSON Schema file."""
    with schema_path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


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

    except (OSError, yaml.YAMLError, jsonschema.SchemaError) as error:
        return [
            ValidationIssue(
                file=document_path,
                message=str(error),
            )
        ]


def validate_workspace(root: Path) -> list[ValidationIssue]:
    """Validate all currently supported career records."""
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
                file=profile_path,
                message="Profile file is missing. Run 'resumeforge init'.",
            )
        )

    record_directories = {
        "employment": root / "data/career/employment",
        "achievement": root / "data/career/achievements",
    }

    for record_type, directory in record_directories.items():
        if not directory.exists():
            continue

        schema_path = schemas_dir / SCHEMA_FILES[record_type]

        for document_path in sorted(directory.glob("*.yaml")):
            issues.extend(validate_document(document_path, schema_path))

        for document_path in sorted(directory.glob("*.yml")):
            issues.extend(validate_document(document_path, schema_path))

    return issues

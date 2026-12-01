"""Storage operations for career records."""

from pathlib import Path
from typing import Any

import yaml


def _definitions() -> dict:
    """Load record definitions without creating a module import cycle."""
    from resumeforge.records import RECORD_TYPES

    return RECORD_TYPES


def record_directory(root: Path, record_type: str) -> Path:
    """Return the storage directory for a record type."""
    definitions = _definitions()

    try:
        relative_path = definitions[record_type]["directory"]
    except KeyError as error:
        raise ValueError(f"Unknown record type: {record_type}") from error

    return root / relative_path


def iter_record_files(root: Path, record_type: str | None = None):
    """Iterate over stored record files."""
    definitions = _definitions()
    record_types = [record_type] if record_type else sorted(definitions)

    for current_type in record_types:
        directory = record_directory(root, current_type)

        if not directory.exists():
            continue

        for pattern in ("*.yaml", "*.yml"):
            yield current_type, from_directory(directory, pattern)


def from_directory(directory: Path, pattern: str):
    """Yield files matching a directory pattern."""
    yield from sorted(directory.glob(pattern))


def load_record(path: Path) -> dict[str, Any]:
    """Load one YAML record."""
    with path.open("r", encoding="utf-8") as file:
        record = yaml.safe_load(file)

    if not isinstance(record, dict):
        raise ValueError(f"{path} must contain a YAML mapping.")

    return record


def load_records(
    root: Path,
    record_type: str | None = None,
) -> list[tuple[str, Path, dict[str, Any]]]:
    """Load records, preserving their type and source path."""
    records = []

    for current_type, paths in iter_record_files(root, record_type):
        for path in paths:
            records.append((current_type, path, load_record(path)))

    return records


def generate_record_id(root: Path, record_type: str) -> str:
    """Generate the next available ID for a record type."""
    definitions = _definitions()

    try:
        prefix = definitions[record_type]["prefix"]
    except KeyError as error:
        raise ValueError(f"Unknown record type: {record_type}") from error

    highest = 0

    for _, _, record in load_records(root, record_type):
        record_id = record.get("record_id", "")

        if not isinstance(record_id, str):
            continue

        expected_prefix = f"{prefix}-"

        if record_id.startswith(expected_prefix):
            suffix = record_id[len(expected_prefix) :]

            if suffix.isdigit():
                highest = max(highest, int(suffix))

    return f"{prefix}-{highest + 1:03d}"


def find_record(
    root: Path,
    record_id: str,
) -> tuple[str, Path, dict[str, Any]] | None:
    """Find a record by its stable ID."""
    for record_type, path, record in load_records(root):
        if record.get("record_id") == record_id:
            return record_type, path, record

    return None


def save_record(
    root: Path,
    record_type: str,
    record: dict[str, Any],
) -> Path:
    """Validate and save a new record without overwriting existing data."""
    from resumeforge.validation import validate_document

    definitions = _definitions()
    directory = record_directory(root, record_type)
    directory.mkdir(parents=True, exist_ok=True)

    record_id = record.get("record_id")

    if not isinstance(record_id, str) or not record_id:
        raise ValueError("A valid record_id is required.")

    if find_record(root, record_id):
        raise ValueError(f"Record ID already exists: {record_id}")

    prefix = definitions[record_type]["prefix"]

    if not record_id.startswith(f"{prefix}-"):
        raise ValueError(f"{record_type} IDs must begin with {prefix}-.")

    schema_path = root / "schemas" / f"{record_type}.schema.json"
    temporary_path = directory / f".{record_id.lower()}.validation.yaml"

    if temporary_path.exists():
        raise FileExistsError(f"Temporary validation file already exists: {temporary_path}")

    try:
        temporary_path.write_text(
            yaml.safe_dump(
                record,
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )

        issues = validate_document(temporary_path, schema_path)

        if issues:
            details = "\n".join(str(issue) for issue in issues)
            raise ValueError(f"Record validation failed:\n{details}")

    finally:
        temporary_path.unlink(missing_ok=True)

    destination = directory / f"{record_id.lower()}.yaml"

    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite {destination}")

    destination.write_text(
        yaml.safe_dump(
            record,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    return destination

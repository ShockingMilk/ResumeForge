import json
from pathlib import Path

import pytest

from resumeforge.validation import validate_document, validate_workspace


@pytest.fixture
def schema_directory(tmp_path: Path) -> Path:
    directory = tmp_path / "schemas"
    directory.mkdir()

    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}},
    }

    (directory / "test.schema.json").write_text(
        json.dumps(schema),
        encoding="utf-8",
    )

    return directory


def test_valid_document_passes(
    tmp_path: Path,
    schema_directory: Path,
) -> None:
    document = tmp_path / "valid.yaml"
    document.write_text("name: ResumeForge\n", encoding="utf-8")

    issues = validate_document(
        document,
        schema_directory / "test.schema.json",
    )

    assert issues == []


def test_invalid_document_returns_issue(
    tmp_path: Path,
    schema_directory: Path,
) -> None:
    document = tmp_path / "invalid.yaml"
    document.write_text("other: value\n", encoding="utf-8")

    issues = validate_document(
        document,
        schema_directory / "test.schema.json",
    )

    assert len(issues) == 1
    assert "name" in issues[0].message


def test_invalid_yaml_returns_issue(
    tmp_path: Path,
    schema_directory: Path,
) -> None:
    document = tmp_path / "invalid.yaml"
    document.write_text("name: [broken\n", encoding="utf-8")

    issues = validate_document(
        document,
        schema_directory / "test.schema.json",
    )

    assert len(issues) == 1


def test_workspace_reports_missing_profile(tmp_path: Path) -> None:
    (tmp_path / "schemas").mkdir()

    issues = validate_workspace(tmp_path)

    assert any("missing" in issue.message.lower() for issue in issues)

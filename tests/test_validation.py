import json
from pathlib import Path

import pytest

from resumeforge.initialization import initialize_workspace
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


def test_initialized_workspace_validates(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]

    import shutil

    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    initialize_workspace(tmp_path)

    assert validate_workspace(tmp_path) == []


def test_workspace_detects_unknown_reference(tmp_path: Path) -> None:
    import shutil

    project_root = Path(__file__).resolve().parents[1]
    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    initialize_workspace(tmp_path)

    employment_directory = tmp_path / "data/career/employment"
    employment_directory.mkdir(parents=True, exist_ok=True)

    (employment_directory / "emp-001.yaml").write_text(
        """
schema_version: "1.0"
record_id: EMP-001
employer: Example Organization
job_title: Systems Administrator
start_date: "2020-01"
end_date: null
current: true
hours_per_week: 40
description: ""
responsibilities: []
accomplishment_ids:
  - ACH-999
verification_status: user_confirmed
privacy: private
notes: ""
""",
        encoding="utf-8",
    )

    issues = validate_workspace(tmp_path)

    assert any("ACH-999" in issue.message for issue in issues)


def test_workspace_detects_reversed_dates(tmp_path: Path) -> None:
    import shutil

    project_root = Path(__file__).resolve().parents[1]
    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    initialize_workspace(tmp_path)

    education_directory = tmp_path / "data/career/education"
    education_directory.mkdir(parents=True, exist_ok=True)

    (education_directory / "edu-001.yaml").write_text(
        """
schema_version: "1.0"
record_id: EDU-001
institution: Example University
credential: Associate Degree
field_of_study: Information Technology
start_date: "2022-01"
end_date: "2020-01"
completion_status: completed
description: ""
verification_status: user_confirmed
privacy: private
notes: ""
""",
        encoding="utf-8",
    )

    issues = validate_workspace(tmp_path)

    assert any("earlier than start_date" in issue.message for issue in issues)

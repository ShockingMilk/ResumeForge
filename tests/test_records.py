import shutil
from pathlib import Path

import pytest

from resumeforge.initialization import initialize_workspace
from resumeforge.record_store import (
    find_record,
    generate_record_id,
    load_records,
    save_record,
)
from resumeforge.records import RECORD_TYPES, create_record_interactively
from resumeforge.validation import validate_workspace


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    project_root = Path(__file__).resolve().parents[1]

    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    initialize_workspace(tmp_path)

    return tmp_path


def test_all_record_types_have_definitions() -> None:
    expected = {
        "employment",
        "achievement",
        "education",
        "certification",
        "skill",
        "project",
        "volunteer",
        "evidence",
    }

    assert set(RECORD_TYPES) == expected


def test_record_id_generation_starts_at_one(workspace: Path) -> None:
    assert generate_record_id(workspace, "employment") == "EMP-001"


def test_record_id_generation_increments(workspace: Path) -> None:
    employment = {
        "schema_version": "1.0",
        "record_id": "EMP-001",
        "employer": "Example Organization",
        "job_title": "Systems Administrator",
        "location": "",
        "start_date": "2020-01",
        "end_date": None,
        "current": True,
        "hours_per_week": 40,
        "description": "",
        "responsibilities": [],
        "accomplishment_ids": [],
        "verification_status": "user_confirmed",
        "privacy": "private",
        "notes": "",
    }

    save_record(workspace, "employment", employment)

    assert generate_record_id(workspace, "employment") == "EMP-002"


def test_save_and_find_record(workspace: Path) -> None:
    achievement = {
        "schema_version": "1.0",
        "record_id": "ACH-001",
        "title": "Improved system reliability",
        "summary": "Documented and implemented system improvements.",
        "start_date": None,
        "end_date": None,
        "related_employment_id": None,
        "skills": ["System administration"],
        "technologies": [],
        "outcomes": [],
        "evidence_ids": [],
        "verification_status": "user_confirmed",
        "privacy": "private",
        "notes": "",
    }

    path = save_record(workspace, "achievement", achievement)

    assert path.exists()

    result = find_record(workspace, "ACH-001")

    assert result is not None
    assert result[0] == "achievement"
    assert result[2]["title"] == "Improved system reliability"


def test_duplicate_id_is_rejected(workspace: Path) -> None:
    achievement = {
        "schema_version": "1.0",
        "record_id": "ACH-001",
        "title": "First achievement",
        "summary": "First summary.",
        "start_date": None,
        "end_date": None,
        "related_employment_id": None,
        "skills": [],
        "technologies": [],
        "outcomes": [],
        "evidence_ids": [],
        "verification_status": "user_confirmed",
        "privacy": "private",
        "notes": "",
    }

    save_record(workspace, "achievement", achievement)

    duplicate = achievement.copy()
    duplicate["title"] = "Second achievement"

    with pytest.raises(ValueError, match="already exists"):
        save_record(workspace, "achievement", duplicate)


def test_invalid_record_is_not_saved(workspace: Path) -> None:
    invalid_record = {
        "schema_version": "1.0",
        "record_id": "EMP-001",
        "employer": "",
        "job_title": "Systems Administrator",
        "start_date": "2020-01",
        "end_date": None,
        "current": True,
        "verification_status": "user_confirmed",
        "privacy": "private",
    }

    with pytest.raises(ValueError, match="validation failed"):
        save_record(workspace, "employment", invalid_record)

    assert not (workspace / "data/career/employment/emp-001.yaml").exists()


def test_load_records_returns_saved_records(workspace: Path) -> None:
    record = {
        "schema_version": "1.0",
        "record_id": "ACH-001",
        "title": "Completed project",
        "summary": "Finished a project.",
        "start_date": None,
        "end_date": None,
        "related_employment_id": None,
        "skills": [],
        "technologies": [],
        "outcomes": [],
        "evidence_ids": [],
        "verification_status": "user_confirmed",
        "privacy": "private",
        "notes": "",
    }

    save_record(workspace, "achievement", record)

    records = load_records(workspace, "achievement")

    assert len(records) == 1
    assert records[0][2]["record_id"] == "ACH-001"


def test_complete_workspace_has_no_issues(workspace: Path) -> None:
    assert validate_workspace(workspace) == []


def test_interactive_employment_creation(workspace: Path) -> None:
    answers = iter(
        [
            "Example Organization",
            "Systems Administrator",
            "Remote",
            "2020-01",
            "",
            "yes",
            "40",
            "",
            "System administration, troubleshooting",
            "",
        ]
    )

    record = create_record_interactively(
        workspace,
        "employment",
        input_fn=lambda _: next(answers),
        output_fn=lambda _: None,
    )

    assert record["record_id"] == "EMP-001"
    assert record["employer"] == "Example Organization"
    assert record["current"] is True
    assert record["end_date"] is None

    result = find_record(workspace, "EMP-001")

    assert result is not None

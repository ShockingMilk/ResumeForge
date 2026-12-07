from pathlib import Path

import pytest

from resumeforge.initialization import initialize_workspace
from resumeforge.services.career import (
    create_career_record,
    get_career_record,
    list_career_records,
)
from resumeforge.services.workspace import (
    get_workspace_status,
    require_initialized_workspace,
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    initialize_workspace(tmp_path)
    return tmp_path


def test_workspace_status_reports_initialized_workspace(
    workspace: Path,
) -> None:
    status = get_workspace_status(workspace)

    assert status["root"] == workspace
    assert status["initialized"] is True
    assert status["profile_exists"] is True
    assert status["schemas_complete"] is True
    assert status["missing_schemas"] == []


def test_workspace_status_does_not_initialize_missing_workspace(
    tmp_path: Path,
) -> None:
    status = get_workspace_status(tmp_path)

    assert status["initialized"] is False
    assert status["profile_exists"] is False
    assert not (tmp_path / "data").exists()


def test_require_initialized_workspace_rejects_missing_workspace(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Run 'resumeforge init' first"):
        require_initialized_workspace(tmp_path)


def test_require_initialized_workspace_returns_resolved_root(
    workspace: Path,
) -> None:
    assert require_initialized_workspace(workspace) == workspace.resolve()


def test_create_career_record_saves_employment(
    workspace: Path,
) -> None:
    result = create_career_record(
        workspace,
        "employment",
        {
            "employer": "Example Organization",
            "job_title": "Systems Administrator",
            "location": "Remote",
            "start_date": "2020-01",
            "current": True,
            "hours_per_week": 40,
            "responsibilities": [
                "System administration",
                "Troubleshooting",
            ],
        },
    )

    record = result["record"]

    assert result["record_type"] == "employment"
    assert result["path"].is_file()
    assert record["record_id"] == "EMP-001"
    assert record["employer"] == "Example Organization"
    assert record["current"] is True
    assert record["end_date"] is None
    assert record["verification_status"] == "unverified"
    assert record["privacy"] == "private"
    assert record["notes"] == ""


def test_create_career_record_uses_independent_list_defaults(
    workspace: Path,
) -> None:
    first = create_career_record(
        workspace,
        "achievement",
        {
            "title": "First achievement",
            "summary": "First summary.",
        },
    )

    first["record"]["skills"].append("System administration")

    second = create_career_record(
        workspace,
        "achievement",
        {
            "title": "Second achievement",
            "summary": "Second summary.",
        },
    )

    assert second["record"]["skills"] == []


def test_create_career_record_rejects_unknown_type(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Unknown record type"):
        create_career_record(workspace, "unknown", {})


def test_create_career_record_rejects_unknown_fields(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Unknown fields"):
        create_career_record(
            workspace,
            "achievement",
            {
                "title": "Example",
                "summary": "Example summary.",
                "record_id": "ACH-999",
            },
        )


def test_create_career_record_uses_schema_validation(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="validation failed"):
        create_career_record(
            workspace,
            "achievement",
            {
                "title": "",
                "summary": "Example summary.",
            },
        )

    assert list_career_records(workspace, "achievement") == []


def test_list_and_get_career_records(
    workspace: Path,
) -> None:
    created = create_career_record(
        workspace,
        "achievement",
        {
            "title": "Improved system reliability",
            "summary": "Documented and implemented system improvements.",
        },
    )

    records = list_career_records(workspace, "achievement")

    assert len(records) == 1
    assert records[0]["record"]["record_id"] == "ACH-001"
    assert records[0]["record_type"] == "achievement"

    retrieved = get_career_record(workspace, "ACH-001")

    assert retrieved is not None
    assert retrieved["path"] == created["path"]
    assert retrieved["record"]["title"] == "Improved system reliability"


def test_get_career_record_returns_none_for_missing_id(
    workspace: Path,
) -> None:
    assert get_career_record(workspace, "ACH-999") is None


def test_list_career_records_rejects_unknown_type(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Unknown record type"):
        list_career_records(workspace, "unknown")

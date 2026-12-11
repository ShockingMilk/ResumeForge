"""Tests for interactive Resume Studio workflow editing services."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from resumeforge.initialization import initialize_workspace
from resumeforge.services import resumes

JOB_ID = "sample-systems-administrator-1234abcd"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    initialize_workspace(tmp_path)
    return tmp_path


def write_yaml(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(document, sort_keys=False),
        encoding="utf-8",
    )


def read_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def selection_path(workspace: Path) -> Path:
    return workspace / "job-postings" / "selections" / f"{JOB_ID}.yaml"


def priority_path(workspace: Path) -> Path:
    return workspace / "job-postings" / "priorities" / f"{JOB_ID}.yaml"


def tailoring_path(workspace: Path) -> Path:
    return workspace / "job-postings" / "tailoring" / f"{JOB_ID}.yaml"


def write_selection(
    workspace: Path,
    *,
    status: str = "draft",
    match_report_reviewed: bool = False,
    records: list[dict[str, Any]] | None = None,
) -> Path:
    path = selection_path(workspace)
    write_yaml(
        path,
        {
            "selection_version": 1,
            "job_id": JOB_ID,
            "status": status,
            "match_report_reviewed": match_report_reviewed,
            "records": records
            if records is not None
            else [
                {
                    "record_id": "ACH-001",
                    "record_type": "achievement",
                    "decision": "pending",
                    "user_notes": "",
                }
            ],
        },
    )
    return path


def write_priority_plan(
    workspace: Path,
    *,
    review_status: str = "needs_user_review",
    requirements: list[dict[str, Any]] | None = None,
) -> Path:
    path = priority_path(workspace)
    write_yaml(
        path,
        {
            "prioritization_version": 1,
            "job_id": JOB_ID,
            "review_status": review_status,
            "requirements": requirements
            if requirements is not None
            else [
                {
                    "requirement_id": "REQ-001",
                    "text": "Manage synthetic systems.",
                    "classification": "required",
                    "priority": "high",
                    "priority_review_status": "needs_review",
                    "priority_notes": "",
                }
            ],
        },
    )
    return path


def write_tailoring_plan(
    workspace: Path,
    *,
    review_status: str = "needs_user_review",
    approval_status: str = "not_approved",
    items: list[dict[str, Any]] | None = None,
) -> Path:
    path = tailoring_path(workspace)
    write_yaml(
        path,
        {
            "tailoring_version": 1,
            "job_id": JOB_ID,
            "review_status": review_status,
            "approval_status": approval_status,
            "items": items
            if items is not None
            else [
                {
                    "item_id": "ACH-001:summary",
                    "decision": "pending",
                    "wording_decision": "original",
                    "original_text": "Original synthetic wording.",
                    "suggested_text": "Suggested synthetic wording.",
                    "approved_text": None,
                    "item_review_status": "needs_review",
                    "user_notes": "",
                }
            ],
        },
    )
    return path


# ---------------------------------------------------------------------------
# Career selection
# ---------------------------------------------------------------------------


def test_update_selection_records_decisions_and_approval(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = write_selection(workspace)

    approved_candidates: list[dict[str, Any]] = []

    def fake_approved_records(
        root: Path,
        selection: dict[str, Any],
    ) -> list[dict[str, Any]]:
        approved_candidates.append(selection)
        assert selection["status"] == "approved"
        assert selection["match_report_reviewed"] is True
        assert selection["records"][0]["decision"] == "include"
        return [{"record_id": "ACH-001"}]

    monkeypatch.setattr(resumes, "_approved_records", fake_approved_records)

    result = resumes.update_resume_selection(
        workspace,
        JOB_ID,
        decisions={"ACH-001": "include"},
        notes={"ACH-001": "Relevant synthetic example."},
        match_report_reviewed=True,
        approve=True,
    )

    assert result["selection"]["status"] == "approved"
    assert result["selection"]["records"][0]["user_notes"] == ("Relevant synthetic example.")
    assert len(approved_candidates) == 1
    assert read_yaml(path)["status"] == "approved"


def test_selection_edit_invalidates_previous_approval(
    workspace: Path,
) -> None:
    write_selection(
        workspace,
        status="approved",
        match_report_reviewed=True,
        records=[
            {
                "record_id": "ACH-001",
                "record_type": "achievement",
                "decision": "include",
                "user_notes": "",
            }
        ],
    )

    result = resumes.update_resume_selection(
        workspace,
        JOB_ID,
        notes={"ACH-001": "Updated review note."},
    )

    assert result["selection"]["status"] == "draft"


def test_selection_no_op_preserves_previous_approval(
    workspace: Path,
) -> None:
    write_selection(
        workspace,
        status="approved",
        match_report_reviewed=True,
        records=[
            {
                "record_id": "ACH-001",
                "record_type": "achievement",
                "decision": "include",
                "user_notes": "Existing note.",
            }
        ],
    )

    result = resumes.update_resume_selection(
        workspace,
        JOB_ID,
        decisions={"ACH-001": "include"},
        notes={"ACH-001": "Existing note."},
        match_report_reviewed=True,
    )

    assert result["selection"]["status"] == "approved"


def test_selection_can_be_approved_without_content_changes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_selection(
        workspace,
        status="draft",
        match_report_reviewed=True,
        records=[
            {
                "record_id": "ACH-001",
                "record_type": "achievement",
                "decision": "include",
                "user_notes": "",
            }
        ],
    )

    monkeypatch.setattr(
        resumes,
        "_approved_records",
        lambda root, selection: [{"record_id": "ACH-001"}],
    )

    result = resumes.update_resume_selection(
        workspace,
        JOB_ID,
        approve=True,
    )

    assert result["selection"]["status"] == "approved"


def test_selection_cannot_be_approved_without_match_review(
    workspace: Path,
) -> None:
    write_selection(workspace)

    with pytest.raises(ValueError, match="matching report"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            approve=True,
        )


def test_selection_rejects_unknown_record_ids(
    workspace: Path,
) -> None:
    write_selection(workspace)

    with pytest.raises(ValueError, match="Unknown career record IDs"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            decisions={"ACH-999": "include"},
        )


def test_selection_rejects_non_string_decision_values(
    workspace: Path,
) -> None:
    write_selection(workspace)

    with pytest.raises(ValueError, match="Invalid selection decision"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            decisions={"ACH-001": ["include"]},
        )


def test_selection_rejects_non_string_mapping_keys(
    workspace: Path,
) -> None:
    write_selection(workspace)

    with pytest.raises(ValueError, match="string IDs"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            decisions={1: "include"},
        )


def test_selection_rejects_duplicate_record_ids(
    workspace: Path,
) -> None:
    write_selection(
        workspace,
        records=[
            {
                "record_id": "ACH-001",
                "record_type": "achievement",
                "decision": "pending",
                "user_notes": "",
            },
            {
                "record_id": "ACH-001",
                "record_type": "achievement",
                "decision": "pending",
                "user_notes": "",
            },
        ],
    )

    with pytest.raises(ValueError, match="Duplicate record_id"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            decisions={"ACH-001": "include"},
        )


def test_selection_rejects_non_text_notes(
    workspace: Path,
) -> None:
    write_selection(workspace)

    with pytest.raises(ValueError, match="must be text"):
        resumes.update_resume_selection(
            workspace,
            JOB_ID,
            notes={"ACH-001": 123},
        )


# ---------------------------------------------------------------------------
# Resume profiles
# ---------------------------------------------------------------------------


def test_list_resume_profiles_uses_initialized_workspace(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = [
        {
            "profile_id": "default",
            "name": "Default",
            "version": "1",
            "description": "Default profile.",
        }
    ]

    monkeypatch.setattr(
        resumes,
        "list_resume_profiles",
        lambda root: expected,
    )

    assert resumes.list_resume_profiles_for_workspace(workspace) == expected


# ---------------------------------------------------------------------------
# Requirement prioritization
# ---------------------------------------------------------------------------


def test_priority_change_invalidates_entire_previous_review(
    workspace: Path,
) -> None:
    write_priority_plan(
        workspace,
        review_status="reviewed",
        requirements=[
            {
                "requirement_id": "REQ-001",
                "text": "Manage synthetic systems.",
                "classification": "required",
                "priority": "high",
                "priority_review_status": "reviewed",
                "priority_notes": "",
            },
            {
                "requirement_id": "REQ-002",
                "text": "Document synthetic procedures.",
                "classification": "preferred",
                "priority": "medium",
                "priority_review_status": "reviewed",
                "priority_notes": "",
            },
        ],
    )

    result = resumes.update_resume_priority_plan(
        workspace,
        JOB_ID,
        priorities={"REQ-001": "low", "REQ-002": "medium"},
    )

    assert result["plan"]["review_status"] == "needs_user_review"
    assert all(
        item["priority_review_status"] == "needs_review" for item in result["plan"]["requirements"]
    )


def test_priority_note_change_invalidates_previous_review(
    workspace: Path,
) -> None:
    write_priority_plan(
        workspace,
        review_status="reviewed",
        requirements=[
            {
                "requirement_id": "REQ-001",
                "text": "Manage synthetic systems.",
                "classification": "required",
                "priority": "high",
                "priority_review_status": "reviewed",
                "priority_notes": "Existing note.",
            }
        ],
    )

    result = resumes.update_resume_priority_plan(
        workspace,
        JOB_ID,
        priorities={"REQ-001": "high"},
        notes={"REQ-001": "Updated note."},
    )

    assert result["plan"]["review_status"] == "needs_user_review"
    assert result["plan"]["requirements"][0]["priority_review_status"] == "needs_review"


def test_priority_save_without_review_does_not_mark_items_reviewed(
    workspace: Path,
) -> None:
    path = write_priority_plan(workspace)

    result = resumes.update_resume_priority_plan(
        workspace,
        JOB_ID,
        priorities={"REQ-001": "medium"},
        mark_reviewed=False,
    )

    requirement = result["plan"]["requirements"][0]

    assert result["validated"] is False
    assert result["plan"]["review_status"] == "needs_user_review"
    assert requirement["priority_review_status"] == "needs_review"

    stored = read_yaml(path)
    assert stored["review_status"] == "needs_user_review"
    assert stored["requirements"][0]["priority_review_status"] == "needs_review"


def test_update_priority_plan_marks_every_requirement_reviewed(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        resumes,
        "_priority_source_state",
        lambda root, job_id, plan: (True, None),
    )

    path = write_priority_plan(workspace)

    result = resumes.update_resume_priority_plan(
        workspace,
        JOB_ID,
        priorities={"REQ-001": "medium"},
        notes={"REQ-001": "Balanced emphasis."},
        mark_reviewed=True,
    )

    requirement = result["plan"]["requirements"][0]

    assert result["validated"] is True
    assert result["plan"]["review_status"] == "reviewed"
    assert requirement["priority"] == "medium"
    assert requirement["priority_review_status"] == "reviewed"
    assert requirement["priority_notes"] == "Balanced emphasis."
    assert read_yaml(path)["review_status"] == "reviewed"


def test_priority_plan_cannot_be_marked_reviewed_with_missing_items(
    workspace: Path,
) -> None:
    write_priority_plan(
        workspace,
        requirements=[
            {
                "requirement_id": "REQ-001",
                "text": "Manage synthetic systems.",
                "classification": "required",
                "priority": "high",
                "priority_review_status": "needs_review",
                "priority_notes": "",
            },
            {
                "requirement_id": "REQ-002",
                "text": "Document synthetic procedures.",
                "classification": "preferred",
                "priority": "medium",
                "priority_review_status": "needs_review",
                "priority_notes": "",
            },
        ],
    )

    with pytest.raises(ValueError, match="every requirement"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={"REQ-001": "high"},
            mark_reviewed=True,
        )


def test_priority_update_rejects_unknown_requirement_ids(
    workspace: Path,
) -> None:
    write_priority_plan(workspace)

    with pytest.raises(ValueError, match="Unknown requirement IDs"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={"REQ-999": "high"},
        )


def test_priority_update_rejects_non_string_priority(
    workspace: Path,
) -> None:
    write_priority_plan(workspace)

    with pytest.raises(ValueError, match="Invalid priority"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={"REQ-001": ["high"]},
        )


def test_priority_update_rejects_non_text_notes(
    workspace: Path,
) -> None:
    write_priority_plan(workspace)

    with pytest.raises(ValueError, match="must be text"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={},
            notes={"REQ-001": 123},
        )


def test_priority_update_rejects_duplicate_requirement_ids(
    workspace: Path,
) -> None:
    write_priority_plan(
        workspace,
        requirements=[
            {
                "requirement_id": "REQ-001",
                "text": "First requirement.",
                "classification": "required",
                "priority": "high",
                "priority_review_status": "needs_review",
                "priority_notes": "",
            },
            {
                "requirement_id": "REQ-001",
                "text": "Duplicate requirement.",
                "classification": "preferred",
                "priority": "medium",
                "priority_review_status": "needs_review",
                "priority_notes": "",
            },
        ],
    )

    with pytest.raises(ValueError, match="Duplicate requirement_id"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={"REQ-001": "high"},
        )


def test_priority_no_op_preserves_review_status(
    workspace: Path,
) -> None:
    write_priority_plan(
        workspace,
        review_status="reviewed",
        requirements=[
            {
                "requirement_id": "REQ-001",
                "text": "Manage synthetic systems.",
                "classification": "required",
                "priority": "high",
                "priority_review_status": "reviewed",
                "priority_notes": "Existing note.",
            }
        ],
    )

    result = resumes.update_resume_priority_plan(
        workspace,
        JOB_ID,
        priorities={"REQ-001": "high"},
        notes={"REQ-001": "Existing note."},
    )

    assert result["plan"]["review_status"] == "reviewed"


def test_priority_validation_failure_does_not_write_plan(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        resumes,
        "_priority_source_state",
        lambda root, job_id, plan: (True, None),
    )

    path = write_priority_plan(workspace)
    original = path.read_bytes()

    def reject_plan(plan: dict[str, Any], job_id: str) -> None:
        raise ValueError("Synthetic validation failure.")

    monkeypatch.setattr(resumes, "validate_priority_plan", reject_plan)

    with pytest.raises(ValueError, match="Synthetic validation failure"):
        resumes.update_resume_priority_plan(
            workspace,
            JOB_ID,
            priorities={"REQ-001": "medium"},
            mark_reviewed=True,
        )

    assert path.read_bytes() == original


# ---------------------------------------------------------------------------
# Resume tailoring
# ---------------------------------------------------------------------------


def test_update_tailoring_plan_requires_complete_review_before_approval(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        resumes,
        "_require_current_priority_plan",
        lambda root, job_id: ({}, {}),
    )

    path = write_tailoring_plan(workspace)

    validated: list[dict[str, Any]] = []

    def fake_validate(
        root: Path,
        plan: dict[str, Any],
        job_id: str,
    ) -> None:
        assert plan["review_status"] == "reviewed"
        assert plan["approval_status"] == "approved"
        assert plan["items"][0]["item_review_status"] == "reviewed"
        validated.append(plan)

    monkeypatch.setattr(
        resumes,
        "validate_tailoring_plan",
        fake_validate,
    )

    result = resumes.update_resume_tailoring_plan(
        workspace,
        JOB_ID,
        decisions={
            "ACH-001:summary": {
                "decision": "include",
                "wording_decision": "original",
                "user_notes": "Retain original wording.",
            }
        },
        mark_reviewed=True,
        approve=True,
    )

    assert result["validated"] is True
    assert result["plan"]["approval_status"] == "approved"
    assert len(validated) == 1
    assert read_yaml(path)["approval_status"] == "approved"


def test_tailoring_edit_invalidates_previous_approval(
    workspace: Path,
) -> None:
    write_tailoring_plan(
        workspace,
        review_status="reviewed",
        approval_status="approved",
        items=[
            {
                "item_id": "ACH-001:summary",
                "decision": "include",
                "wording_decision": "original",
                "original_text": "Original synthetic wording.",
                "suggested_text": "Suggested synthetic wording.",
                "approved_text": None,
                "item_review_status": "reviewed",
                "user_notes": "",
            }
        ],
    )

    result = resumes.update_resume_tailoring_plan(
        workspace,
        JOB_ID,
        decisions={
            "ACH-001:summary": {
                "user_notes": "Needs another look.",
            }
        },
    )

    assert result["plan"]["review_status"] == "needs_user_review"
    assert result["plan"]["approval_status"] == "not_approved"
    assert result["plan"]["items"][0]["item_review_status"] == "needs_review"


def test_tailoring_no_op_preserves_previous_approval(
    workspace: Path,
) -> None:
    write_tailoring_plan(
        workspace,
        review_status="reviewed",
        approval_status="approved",
        items=[
            {
                "item_id": "ACH-001:summary",
                "decision": "include",
                "wording_decision": "original",
                "original_text": "Original synthetic wording.",
                "suggested_text": "Suggested synthetic wording.",
                "approved_text": None,
                "item_review_status": "reviewed",
                "user_notes": "Existing note.",
            }
        ],
    )

    result = resumes.update_resume_tailoring_plan(
        workspace,
        JOB_ID,
        decisions={
            "ACH-001:summary": {
                "decision": "include",
                "wording_decision": "original",
                "user_notes": "Existing note.",
            }
        },
    )

    assert result["plan"]["review_status"] == "reviewed"
    assert result["plan"]["approval_status"] == "approved"
    assert result["plan"]["items"][0]["item_review_status"] == "reviewed"


def test_tailoring_cannot_be_approved_without_marking_reviewed(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="must be reviewed"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={},
            approve=True,
        )


def test_tailoring_review_requires_every_item(
    workspace: Path,
) -> None:
    write_tailoring_plan(
        workspace,
        items=[
            {
                "item_id": "ACH-001:summary",
                "decision": "pending",
                "wording_decision": "original",
                "original_text": "Original synthetic wording.",
                "suggested_text": "Suggested synthetic wording.",
                "approved_text": None,
                "item_review_status": "needs_review",
                "user_notes": "",
            },
            {
                "item_id": "ACH-001:description:000",
                "decision": "pending",
                "wording_decision": "original",
                "original_text": "Original synthetic detail.",
                "suggested_text": "Suggested synthetic detail.",
                "approved_text": None,
                "item_review_status": "needs_review",
                "user_notes": "",
            },
        ],
    )

    with pytest.raises(ValueError, match="every tailoring item"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "decision": "include",
                }
            },
            mark_reviewed=True,
        )


def test_tailoring_rejects_unknown_item_ids(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="Unknown tailoring item IDs"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-999:summary": {
                    "decision": "include",
                }
            },
        )


def test_tailoring_rejects_invalid_decision_values(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="Invalid content decision"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "decision": ["include"],
                }
            },
        )


def test_tailoring_rejects_invalid_wording_values(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="Invalid wording decision"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "wording_decision": ["original"],
                }
            },
        )


def test_tailoring_rejects_unknown_update_fields(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="Unsupported tailoring fields"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "internal_status": "approved",
                }
            },
        )


def test_tailoring_rejects_non_text_notes(
    workspace: Path,
) -> None:
    write_tailoring_plan(workspace)

    with pytest.raises(ValueError, match="Review notes"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "user_notes": 123,
                }
            },
        )


def test_tailoring_validation_failure_does_not_write_approval(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        resumes,
        "_require_current_priority_plan",
        lambda root, job_id: ({}, {}),
    )

    path = write_tailoring_plan(workspace)
    original = path.read_bytes()

    def reject_plan(
        root: Path,
        plan: dict[str, Any],
        job_id: str,
    ) -> None:
        raise ValueError("Synthetic tailoring validation failure.")

    monkeypatch.setattr(resumes, "validate_tailoring_plan", reject_plan)

    with pytest.raises(
        ValueError,
        match="Synthetic tailoring validation failure",
    ):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "decision": "include",
                }
            },
            mark_reviewed=True,
            approve=True,
        )

    assert path.read_bytes() == original


def test_tailoring_rejects_duplicate_item_ids(
    workspace: Path,
) -> None:
    write_tailoring_plan(
        workspace,
        items=[
            {
                "item_id": "ACH-001:summary",
                "decision": "pending",
                "wording_decision": "original",
                "original_text": "First item.",
                "suggested_text": "First suggestion.",
                "approved_text": None,
                "item_review_status": "needs_review",
                "user_notes": "",
            },
            {
                "item_id": "ACH-001:summary",
                "decision": "pending",
                "wording_decision": "original",
                "original_text": "Duplicate item.",
                "suggested_text": "Duplicate suggestion.",
                "approved_text": None,
                "item_review_status": "needs_review",
                "user_notes": "",
            },
        ],
    )

    with pytest.raises(ValueError, match="Duplicate item_id"):
        resumes.update_resume_tailoring_plan(
            workspace,
            JOB_ID,
            decisions={
                "ACH-001:summary": {
                    "decision": "include",
                }
            },
        )

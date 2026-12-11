"""Tests for Resume Studio application services."""

from pathlib import Path
from typing import Any

import pytest

from resumeforge.initialization import initialize_workspace
from resumeforge.services import resumes

JOB_ID = "sample-systems-administrator-1234abcd"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Create an initialized workspace for service tests."""
    initialize_workspace(tmp_path)
    return tmp_path


def test_create_resume_selection_returns_path_and_contents(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selection_path = workspace / "selection.yaml"
    selection = {
        "job_id": JOB_ID,
        "status": "draft",
        "records": [],
    }

    calls: dict[str, Any] = {}

    def fake_create(root, job_id, overwrite=False):
        calls["create"] = (root, job_id, overwrite)
        return selection_path

    def fake_load(root, job_id):
        calls["load"] = (root, job_id)
        return selection

    monkeypatch.setattr(resumes, "create_selection_draft", fake_create)
    monkeypatch.setattr(resumes, "load_selection", fake_load)

    result = resumes.create_resume_selection(
        workspace,
        JOB_ID,
        overwrite=True,
    )

    assert result == {
        "job_id": JOB_ID,
        "selection_path": selection_path,
        "selection": selection,
    }
    assert calls["create"] == (workspace, JOB_ID, True)
    assert calls["load"] == (workspace, JOB_ID)


def test_get_resume_selection_returns_loaded_selection(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selection = {
        "job_id": JOB_ID,
        "status": "approved",
        "records": [],
    }

    monkeypatch.setattr(
        resumes,
        "load_selection",
        lambda root, job_id: selection,
    )

    result = resumes.get_resume_selection(workspace, JOB_ID)

    assert result["job_id"] == JOB_ID
    assert result["selection"] == selection
    assert result["selection_path"] == (
        workspace / "job-postings" / "selections" / f"{JOB_ID}.yaml"
    )


def test_generate_standard_resume_returns_output_metadata(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_path = workspace / "resume.md"
    manifest_path = workspace / "manifest.yaml"
    calls: dict[str, Any] = {}

    def fake_generate(root, job_id, **kwargs):
        calls["arguments"] = (root, job_id, kwargs)
        return output_path, manifest_path

    monkeypatch.setattr(resumes, "generate_resume", fake_generate)

    result = resumes.generate_standard_resume(
        workspace,
        JOB_ID,
        profile_id="technical",
        output_formats=("markdown", "docx"),
        overwrite=True,
    )

    assert result == {
        "job_id": JOB_ID,
        "generation_type": "standard",
        "output_path": output_path,
        "manifest_path": manifest_path,
        "output_formats": ["markdown", "docx"],
    }

    root, job_id, kwargs = calls["arguments"]
    assert root == workspace
    assert job_id == JOB_ID
    assert kwargs == {
        "overwrite": True,
        "profile_id": "technical",
        "output_formats": ("markdown", "docx"),
    }


def test_review_generated_resume_returns_report(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = workspace / "review.yaml"
    report = {
        "job_id": JOB_ID,
        "generation_type": "tailored",
        "quality_status": "passed",
    }

    calls: dict[str, Any] = {}

    def fake_review(root, job_id, *, tailored=False):
        calls["arguments"] = (root, job_id, tailored)
        return report_path, report

    monkeypatch.setattr(resumes, "review_generation", fake_review)

    result = resumes.review_generated_resume(
        workspace,
        JOB_ID,
        tailored=True,
    )

    assert result == {
        "job_id": JOB_ID,
        "generation_type": "tailored",
        "report_path": report_path,
        "report": report,
    }
    assert calls["arguments"] == (workspace, JOB_ID, True)


def test_record_resume_human_review_passes_review_details(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = workspace / "review.yaml"
    report = {
        "job_id": JOB_ID,
        "user_review_status": "completed",
    }

    calls: dict[str, Any] = {}

    def fake_record(root, job_id, **kwargs):
        calls["arguments"] = (root, job_id, kwargs)
        return report_path, report

    monkeypatch.setattr(resumes, "record_human_review", fake_record)

    result = resumes.record_resume_human_review(
        workspace,
        JOB_ID,
        reviewer="Test Reviewer",
        decision="approved",
        notes="Reviewed the generated content.",
        tailored=True,
    )

    assert result["job_id"] == JOB_ID
    assert result["generation_type"] == "tailored"
    assert result["report_path"] == report_path
    assert result["report"] == report

    root, job_id, kwargs = calls["arguments"]
    assert root == workspace
    assert job_id == JOB_ID
    assert kwargs == {
        "reviewer": "Test Reviewer",
        "decision": "approved",
        "notes": "Reviewed the generated content.",
        "tailored": True,
    }


def test_create_resume_tailoring_draft_returns_path_and_plan(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan_path = workspace / "tailoring.yaml"
    plan = {
        "job_id": JOB_ID,
        "review_status": "pending",
        "approval_status": "pending",
        "items": [],
    }

    calls: dict[str, Any] = {}

    monkeypatch.setattr(
        resumes,
        "_require_current_priority_plan",
        lambda root, job_id: ({}, {}),
    )

    def fake_create(root, job_id, *, overwrite=False):
        calls["create"] = (root, job_id, overwrite)
        return plan_path

    def fake_load(root, job_id):
        calls["load"] = (root, job_id)
        return plan

    monkeypatch.setattr(resumes, "create_tailoring_draft", fake_create)
    monkeypatch.setattr(resumes, "load_tailoring_plan", fake_load)

    result = resumes.create_resume_tailoring_draft(
        workspace,
        JOB_ID,
        overwrite=True,
    )

    assert result == {
        "job_id": JOB_ID,
        "plan_path": plan_path,
        "plan": plan,
    }
    assert calls["create"] == (workspace, JOB_ID, True)
    assert calls["load"] == (workspace, JOB_ID)


def test_get_resume_tailoring_plan_returns_loaded_plan(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = {
        "job_id": JOB_ID,
        "review_status": "pending",
        "approval_status": "pending",
        "items": [],
    }

    monkeypatch.setattr(
        resumes,
        "load_tailoring_plan",
        lambda root, job_id: plan,
    )

    result = resumes.get_resume_tailoring_plan(workspace, JOB_ID)

    assert result["job_id"] == JOB_ID
    assert result["plan"] == plan
    assert result["plan_path"] == (workspace / "job-postings" / "tailoring" / f"{JOB_ID}.yaml")


def test_validate_resume_tailoring_plan_loads_and_validates(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = {
        "job_id": JOB_ID,
        "review_status": "reviewed",
        "approval_status": "approved",
        "items": [],
    }

    calls: dict[str, Any] = {}

    monkeypatch.setattr(
        resumes,
        "_require_current_priority_plan",
        lambda root, job_id: ({}, {}),
    )

    def fake_load(root, job_id):
        calls["load"] = (root, job_id)
        return plan

    def fake_validate(root, loaded_plan, job_id):
        calls["validate"] = (root, loaded_plan, job_id)

    monkeypatch.setattr(resumes, "load_tailoring_plan", fake_load)
    monkeypatch.setattr(resumes, "validate_tailoring_plan", fake_validate)

    result = resumes.validate_resume_tailoring_plan(workspace, JOB_ID)

    assert result["job_id"] == JOB_ID
    assert result["plan"] == plan
    assert result["validated"] is True
    assert calls["load"] == (workspace, JOB_ID)
    assert calls["validate"] == (workspace, plan, JOB_ID)


def test_generate_tailored_resume_returns_output_metadata(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_path = workspace / "tailored-resume.md"
    manifest_path = workspace / "tailoring-manifest.yaml"
    calls: dict[str, Any] = {}

    monkeypatch.setattr(
        resumes,
        "_require_current_priority_plan",
        lambda root, job_id: ({}, {}),
    )

    def fake_generate(root, job_id, **kwargs):
        calls["arguments"] = (root, job_id, kwargs)
        return output_path, manifest_path

    monkeypatch.setattr(
        resumes,
        "generate_tailored_resume_core",
        fake_generate,
    )

    result = resumes.generate_tailored_resume(
        workspace,
        JOB_ID,
        profile_id="technical",
        output_formats=("markdown", "pdf"),
        overwrite=True,
    )

    assert result == {
        "job_id": JOB_ID,
        "generation_type": "tailored",
        "output_path": output_path,
        "manifest_path": manifest_path,
        "output_formats": ["markdown", "pdf"],
    }

    root, job_id, kwargs = calls["arguments"]
    assert root == workspace
    assert job_id == JOB_ID
    assert kwargs == {
        "profile_id": "technical",
        "output_formats": ("markdown", "pdf"),
        "overwrite": True,
    }


@pytest.mark.parametrize(
    "job_id",
    [
        "../outside-1234abcd",
        "/tmp/outside-1234abcd",
        "Sample-Systems-Administrator-1234abcd",
        "sample-systems-administrator",
        "sample-systems-administrator-1234abcd.yaml",
    ],
)
def test_resume_services_reject_invalid_job_ids(
    workspace: Path,
    job_id: str,
) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        resumes.get_resume_selection(workspace, job_id)


def test_resume_services_reject_uninitialized_workspace(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Workspace is not initialized"):
        resumes.get_resume_selection(
            tmp_path,
            JOB_ID,
        )

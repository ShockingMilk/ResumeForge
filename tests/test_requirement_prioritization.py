"""Tests for job requirement prioritization."""

from pathlib import Path

import pytest
import yaml

from resumeforge.requirement_prioritization import (
    RequirementPrioritizationError,
    create_priority_draft,
    load_priority_plan,
    validate_priority_plan,
)

JOB_ID = "JOB-001"


def _write_yaml(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(document, sort_keys=False),
        encoding="utf-8",
    )


def _workspace(root: Path) -> None:
    analysis = {
        "analysis_version": 3,
        "job_id": JOB_ID,
        "analysis_status": "reviewed",
        "requirements": [
            {
                "requirement_id": "REQ-001",
                "text": "Five years of systems administration experience.",
                "classification": "required",
                "classification_conflict": False,
                "category": "experience",
                "categories": ["experience"],
                "skill_tags": ["system_administration"],
                "review_status": "reviewed",
            },
            {
                "requirement_id": "REQ-002",
                "text": "Experience with virtualization is preferred.",
                "classification": "preferred",
                "classification_conflict": False,
                "category": "technical_skill",
                "categories": ["technical_skill"],
                "skill_tags": ["virtualization"],
                "review_status": "reviewed",
            },
            {
                "requirement_id": "REQ-003",
                "text": "May support occasional after-hours maintenance.",
                "classification": "inferred",
                "classification_conflict": False,
                "category": "responsibility",
                "categories": ["responsibility"],
                "skill_tags": [],
                "review_status": "reviewed",
            },
        ],
    }

    report = {
        "report_version": 1,
        "job_id": JOB_ID,
        "requirements": [
            {
                "requirement_id": "REQ-001",
                "requirement_text": ("Five years of systems administration experience."),
                "match_classification": "partial",
                "matches": [],
            },
            {
                "requirement_id": "REQ-002",
                "requirement_text": ("Experience with virtualization is preferred."),
                "match_classification": "strong",
                "matches": [],
            },
            {
                "requirement_id": "REQ-003",
                "requirement_text": ("May support occasional after-hours maintenance."),
                "match_classification": "insufficient",
                "matches": [],
            },
        ],
    }

    _write_yaml(
        root / "job-postings" / "analyzed" / f"{JOB_ID}.yaml",
        analysis,
    )
    _write_yaml(
        root / "job-postings" / "matches" / f"{JOB_ID}.yaml",
        report,
    )


def _plan_path(root: Path) -> Path:
    return root / "job-postings" / "priorities" / f"{JOB_ID}.yaml"


def test_create_priority_draft_preserves_classification(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)

    path = create_priority_draft(tmp_path, JOB_ID)
    plan = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert plan["job_id"] == JOB_ID
    assert plan["review_status"] == "needs_user_review"
    assert len(plan["requirements"]) == 3

    required, preferred, inferred = plan["requirements"]

    assert required["classification"] == "required"
    assert required["priority"] == "high"

    assert preferred["classification"] == "preferred"
    assert preferred["priority"] == "medium"

    assert inferred["classification"] == "inferred"
    assert inferred["priority"] == "medium"

    assert all(item["priority_review_status"] == "needs_review" for item in plan["requirements"])


def test_priority_draft_does_not_modify_source_files(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)

    analysis_path = tmp_path / "job-postings" / "analyzed" / f"{JOB_ID}.yaml"
    report_path = tmp_path / "job-postings" / "matches" / f"{JOB_ID}.yaml"

    analysis_before = analysis_path.read_bytes()
    report_before = report_path.read_bytes()

    create_priority_draft(tmp_path, JOB_ID)

    assert analysis_path.read_bytes() == analysis_before
    assert report_path.read_bytes() == report_before


def test_priority_draft_refuses_overwrite_without_permission(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    with pytest.raises(
        RequirementPrioritizationError,
        match="already exists",
    ):
        create_priority_draft(tmp_path, JOB_ID)


def test_priority_draft_allows_explicit_overwrite(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    first_path = create_priority_draft(tmp_path, JOB_ID)

    second_path = create_priority_draft(
        tmp_path,
        JOB_ID,
        overwrite=True,
    )

    assert first_path == second_path
    assert second_path.is_file()


def test_priority_draft_requires_reviewed_analysis(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)

    analysis_path = tmp_path / "job-postings" / "analyzed" / f"{JOB_ID}.yaml"
    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))
    analysis["analysis_status"] = "draft_needs_review"
    _write_yaml(analysis_path, analysis)

    with pytest.raises(
        RequirementPrioritizationError,
        match="must be reviewed",
    ):
        create_priority_draft(tmp_path, JOB_ID)


def test_priority_draft_rejects_mismatched_requirement_text(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)

    report_path = tmp_path / "job-postings" / "matches" / f"{JOB_ID}.yaml"
    report = yaml.safe_load(report_path.read_text(encoding="utf-8"))
    report["requirements"][0]["requirement_text"] = "Different wording"
    _write_yaml(report_path, report)

    with pytest.raises(
        RequirementPrioritizationError,
        match="text differs",
    ):
        create_priority_draft(tmp_path, JOB_ID)


def test_priority_plan_requires_top_level_review(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    plan = load_priority_plan(tmp_path, JOB_ID)

    with pytest.raises(
        RequirementPrioritizationError,
        match="has not been reviewed",
    ):
        validate_priority_plan(plan, JOB_ID)


def test_priority_plan_requires_each_priority_to_be_reviewed(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    plan = load_priority_plan(tmp_path, JOB_ID)
    plan["review_status"] = "reviewed"

    with pytest.raises(
        RequirementPrioritizationError,
        match="priority has not been reviewed",
    ):
        validate_priority_plan(plan, JOB_ID)


def test_priority_plan_accepts_user_reviewed_priorities(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    plan = load_priority_plan(tmp_path, JOB_ID)
    plan["review_status"] = "reviewed"

    plan["requirements"][0]["priority"] = "high"
    plan["requirements"][1]["priority"] = "low"
    plan["requirements"][2]["priority"] = "high"

    for item in plan["requirements"]:
        item["priority_review_status"] = "reviewed"

    validate_priority_plan(plan, JOB_ID)


def test_priority_plan_rejects_invalid_priority(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    plan = load_priority_plan(tmp_path, JOB_ID)
    plan["review_status"] = "reviewed"

    for item in plan["requirements"]:
        item["priority_review_status"] = "reviewed"

    plan["requirements"][0]["priority"] = "mandatory"

    with pytest.raises(
        RequirementPrioritizationError,
        match="invalid priority",
    ):
        validate_priority_plan(plan, JOB_ID)


def test_priority_plan_rejects_duplicate_requirement_ids(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_priority_draft(tmp_path, JOB_ID)

    plan = load_priority_plan(tmp_path, JOB_ID)
    plan["review_status"] = "reviewed"

    for item in plan["requirements"]:
        item["priority_review_status"] = "reviewed"

    duplicate = dict(plan["requirements"][0])
    plan["requirements"].append(duplicate)

    with pytest.raises(
        RequirementPrioritizationError,
        match="Duplicate priority requirement ID",
    ):
        validate_priority_plan(plan, JOB_ID)


@pytest.mark.parametrize(
    "job_id",
    ["../outside", "/absolute", "JOB/001", ""],
)
def test_priority_paths_reject_unsafe_job_ids(
    tmp_path: Path,
    job_id: str,
) -> None:
    _workspace(tmp_path)

    with pytest.raises(
        RequirementPrioritizationError,
        match="Invalid job ID",
    ):
        create_priority_draft(tmp_path, job_id)

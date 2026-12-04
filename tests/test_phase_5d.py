"""Phase 5D ranking, analysis, refinement, and tailoring tests."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
import yaml

from resumeforge.content_analysis import analyze_content
from resumeforge.content_ranking import rank_content_items
from resumeforge.content_refinement import (
    ContentRefinementError,
    suggest_refinement,
    validate_factual_anchors,
)
from resumeforge.job_postings import analyze_posting, import_posting
from resumeforge.matching import match_job
from resumeforge.requirement_prioritization import create_priority_draft
from resumeforge.resume_generation import (
    create_selection_draft,
    generate_resume,
)
from resumeforge.resume_tailoring import (
    ResumeTailoringError,
    create_tailoring_draft,
    generate_tailored_resume,
    load_tailoring_plan,
    validate_tailoring_plan,
)
from resumeforge.validation import validate_workspace

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = REPOSITORY_ROOT / "tests" / "fixtures" / "synthetic_career"

JOB_TITLE = "Systems Administrator"
JOB_COMPANY = "Northstar Technical Services"


def _write_yaml(path: Path, document: dict) -> None:
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        yaml.safe_dump(
            document,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def _file_hashes(directory: Path) -> dict[str, str]:
    """Capture file hashes to detect unintended source-data changes."""
    return {
        str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _copy_synthetic_workspace(destination: Path) -> None:
    """Copy fictional records, schemas, and resume profiles."""
    shutil.copytree(
        FIXTURE_ROOT / "data",
        destination / "data",
    )

    shutil.copytree(
        REPOSITORY_ROOT / "schemas",
        destination / "schemas",
    )

    shutil.copytree(
        REPOSITORY_ROOT / "config" / "resume_profiles",
        destination / "config" / "resume_profiles",
    )


def _prepare_approved_workspace(root: Path) -> str:
    """Prepare a fictional job workflow through approved selection."""
    root.mkdir(
        parents=True,
        exist_ok=True,
    )

    _copy_synthetic_workspace(root)

    assert validate_workspace(root) == []

    posting_text = (FIXTURE_ROOT / "job-posting.txt").read_text(encoding="utf-8")

    posting = import_posting(
        root,
        title=JOB_TITLE,
        company=JOB_COMPANY,
        location="Remote",
        pasted_text=posting_text,
    )

    job_id = posting["job_id"]

    analysis = analyze_posting(
        root,
        job_id,
    )

    assert analysis["requirement_count"] > 0

    analysis_path = root / "job-postings" / "analyzed" / f"{job_id}.yaml"

    analysis_document = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))

    for requirement in analysis_document["requirements"]:
        requirement["review_status"] = "reviewed"
        requirement["classification_conflict"] = False

    analysis_document["analysis_status"] = "reviewed"

    _write_yaml(
        analysis_path,
        analysis_document,
    )

    match_job(root, job_id)

    selection_path = create_selection_draft(
        root,
        job_id,
    )

    selection = yaml.safe_load(selection_path.read_text(encoding="utf-8"))

    selection["match_report_reviewed"] = True

    for record in selection["records"]:
        record["decision"] = "include"

    selection["status"] = "approved"

    _write_yaml(
        selection_path,
        selection,
    )

    priority_path = create_priority_draft(
        root,
        job_id,
    )

    priority_plan = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    priority_plan["review_status"] = "reviewed"

    for requirement in priority_plan["requirements"]:
        requirement["priority_review_status"] = "reviewed"

    _write_yaml(
        priority_path,
        priority_plan,
    )

    return job_id


def _approve_tailoring_plan(
    plan_path: Path,
    *,
    exclude_responsibilities: bool = False,
) -> list[str]:
    """Simulate explicit user decisions for every content item."""
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))

    excluded_text: list[str] = []

    for item in plan["items"]:
        exclude = exclude_responsibilities and item["field"] == "responsibilities"

        item["decision"] = "exclude" if exclude else "include"
        item["item_review_status"] = "reviewed"

        if exclude:
            excluded_text.append(item["original_text"])

        elif item.get("suggested_text"):
            item["wording_decision"] = "suggested"

        else:
            item["wording_decision"] = "original"

    plan["review_status"] = "reviewed"
    plan["approval_status"] = "approved"

    _write_yaml(
        plan_path,
        plan,
    )

    return excluded_text


def test_refinement_only_removes_safe_grammatical_prefixes() -> None:
    original = "I was responsible for maintaining 12 Windows Server systems."

    result = suggest_refinement(original)

    assert result["suggested_text"] == ("Maintaining 12 Windows Server systems.")
    assert result["requires_user_approval"] is True
    assert result["anchor_check"] == "passed"


def test_refinement_rejects_missing_factual_anchors() -> None:
    with pytest.raises(
        ContentRefinementError,
        match="protected factual anchors",
    ):
        validate_factual_anchors(
            "Administered 12 Windows Server systems using PowerShell.",
            "Administered server systems.",
        )


def test_ranking_keeps_relevance_separate_from_priority() -> None:
    item = {
        "item_id": "EMP-001:description",
        "original_text": ("Administered Windows Server systems and PowerShell automation."),
    }

    requirements = [
        {
            "requirement_id": "REQ-HIGH",
            "text": ("Windows Server administration and PowerShell automation."),
            "priority": "high",
            "classification": "required",
            "skill_tags": [
                "windows_server",
                "powershell",
            ],
        },
        {
            "requirement_id": "REQ-LOW",
            "text": ("Windows Server administration and PowerShell automation."),
            "priority": "low",
            "classification": "preferred",
            "skill_tags": [
                "windows_server",
                "powershell",
            ],
        },
    ]

    ranked = rank_content_items(
        [item],
        requirements,
    )

    matches = {match["requirement_id"]: match for match in ranked[0]["matched_requirements"]}

    assert matches["REQ-HIGH"]["relevance_score"] == matches["REQ-LOW"]["relevance_score"]

    assert (
        matches["REQ-HIGH"]["priority_weighted_score"]
        > matches["REQ-LOW"]["priority_weighted_score"]
    )


def test_analysis_does_not_treat_missing_content_as_a_qualification_gap() -> None:
    requirements = [
        {
            "requirement_id": "REQ-001",
            "text": "Kubernetes cluster administration.",
            "classification": "preferred",
            "priority": "medium",
        }
    ]

    result = analyze_content(
        [],
        requirements,
    )

    coverage = result["requirement_coverage"][0]

    assert coverage["coverage_status"] == "no_candidate_content_identified"

    assert "not a confirmed qualification gap" in coverage["interpretation"]


def test_complete_synthetic_tailoring_workflow(
    tmp_path: Path,
) -> None:
    """Exercise ranking, review, approval, and tailored generation."""
    job_id = _prepare_approved_workspace(tmp_path)

    career_directory = tmp_path / "data" / "career"
    original_hashes = _file_hashes(career_directory)

    # Generate the ordinary resume first. Tailored generation must not
    # replace or modify the existing output.
    original_resume_path, _original_manifest_path = generate_resume(
        tmp_path,
        job_id,
        profile_id="technical",
    )

    original_resume_bytes = original_resume_path.read_bytes()

    # Create the item-level tailoring draft.
    tailoring_path = create_tailoring_draft(
        tmp_path,
        job_id,
    )

    plan = load_tailoring_plan(
        tmp_path,
        job_id,
    )

    assert plan["tailoring_version"] == 1
    assert plan["items"]
    assert plan["requirements"]
    assert plan["requirement_coverage"]

    # Verify that unverified records remain explicitly flagged.
    unverified_items = [
        item for item in plan["items"] if item["verification_status"] == "unverified"
    ]

    assert unverified_items

    assert any(
        flag["code"] == "unverified_source_record"
        for item in unverified_items
        for flag in item["analysis_flags"]
    )

    # Every item requires an explicit review decision.
    with pytest.raises(
        ResumeTailoringError,
        match="has not been reviewed",
    ):
        validate_tailoring_plan(
            tmp_path,
            plan,
            job_id,
        )

    # Exclude every responsibility item to test list-field clearing.
    excluded_responsibilities = _approve_tailoring_plan(
        tailoring_path,
        exclude_responsibilities=True,
    )

    assert excluded_responsibilities

    approved_plan = load_tailoring_plan(
        tmp_path,
        job_id,
    )

    validate_tailoring_plan(
        tmp_path,
        approved_plan,
        job_id,
    )

    # Generate a separate tailored output.
    resume_path, manifest_path = generate_tailored_resume(
        tmp_path,
        job_id,
        profile_id="technical",
        output_formats=("markdown",),
    )

    assert resume_path.is_file()
    assert manifest_path.is_file()

    generated = resume_path.read_text(encoding="utf-8")

    assert "Alex Example" in generated
    assert "Windows Server" in generated
    assert "PowerShell" in generated

    # Excluded responsibilities must not leak into the generated resume.
    for excluded_text in excluded_responsibilities:
        assert excluded_text not in generated

    # The original resume must still exist and remain byte-for-byte identical.
    assert original_resume_path.is_file()
    assert original_resume_path.read_bytes() == original_resume_bytes

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["job_id"] == job_id
    assert manifest["formats"] == ["markdown"]
    assert manifest["master_records_modified"] is False
    assert manifest["excluded_item_ids"]
    assert manifest["included_items"]
    assert any(
        "Windows Server" in item
        for item in manifest["content_inventory"]
    )
    assert len(manifest["source_tailoring_sha256"]) == 64

    # The unverified synthetic cloud skill must remain identified in warnings.
    assert any("SKL-004" in warning for warning in manifest["warnings"])

    # No career source file was modified by the tailoring workflow.
    assert _file_hashes(career_directory) == original_hashes


def test_tailoring_rejects_changed_source_career_record(
    tmp_path: Path,
) -> None:
    job_id = _prepare_approved_workspace(tmp_path)

    tailoring_path = create_tailoring_draft(
        tmp_path,
        job_id,
    )

    plan = yaml.safe_load(tailoring_path.read_text(encoding="utf-8"))

    first_item = plan["items"][0]

    source_path = next(
        path
        for path in (tmp_path / "data" / "career").rglob("*.yaml")
        if yaml.safe_load(path.read_text(encoding="utf-8")).get("record_id")
        == first_item["record_id"]
    )

    source_record = yaml.safe_load(source_path.read_text(encoding="utf-8"))

    source_record["notes"] = "Changed after tailoring draft creation."

    _write_yaml(
        source_path,
        source_record,
    )

    _approve_tailoring_plan(tailoring_path)

    changed_plan = yaml.safe_load(tailoring_path.read_text(encoding="utf-8"))

    with pytest.raises(
        ResumeTailoringError,
        match="Source career record changed",
    ):
        validate_tailoring_plan(
            tmp_path,
            changed_plan,
            job_id,
        )


def test_tailoring_refuses_to_overwrite_existing_output_without_permission(
    tmp_path: Path,
) -> None:
    job_id = _prepare_approved_workspace(tmp_path)

    tailoring_path = create_tailoring_draft(
        tmp_path,
        job_id,
    )

    _approve_tailoring_plan(tailoring_path)

    generate_tailored_resume(
        tmp_path,
        job_id,
    )

    with pytest.raises(
        ResumeTailoringError,
        match="Tailored output already exists",
    ):
        generate_tailored_resume(
            tmp_path,
            job_id,
        )

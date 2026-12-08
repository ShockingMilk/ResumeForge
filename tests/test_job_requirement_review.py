"""Tests for Job Workspace requirement editing and approval."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from resumeforge.cli import run_init
from resumeforge.services.jobs import (
    analyze_job_posting,
    approve_job_analysis,
    get_job_analysis,
    import_job_posting,
    update_job_requirement,
)
from resumeforge.web.app import create_app


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    assert run_init(tmp_path) == 0
    return tmp_path


@pytest.fixture
def imported_job(workspace: Path) -> dict:
    return import_job_posting(
        workspace,
        title="Systems Administrator",
        company="Example Organization",
        location="Remote",
        pasted_text=(
            "Responsibilities\n"
            "- Administer Linux servers.\n"
            "- Maintain Windows Server infrastructure.\n\n"
            "Required qualifications\n"
            "- 3+ years of systems administration experience.\n"
            "- Experience with Linux and networking.\n"
        ),
    )


@pytest.fixture
def analyzed_job(workspace: Path, imported_job: dict) -> dict:
    return analyze_job_posting(workspace, imported_job["job_id"])


def _first_requirement(analysis: dict) -> dict:
    assert analysis["requirements"]
    return analysis["requirements"][0]


def _set_all_requirements_reviewed(
    workspace: Path,
    job_id: str,
) -> dict:
    """Prepare a reviewed analysis for tests of later workflow stages."""
    analysis_path = workspace / "job-postings" / "analyzed" / f"{job_id}.yaml"
    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))

    for requirement in analysis["requirements"]:
        requirement["review_status"] = "reviewed"
        requirement["classification_conflict"] = False

    analysis["analysis_status"] = "draft_needs_review"
    analysis_path.write_text(
        yaml.safe_dump(analysis, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return analysis


def test_update_requirement_persists_edited_fields(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    requirement = _first_requirement(analyzed_job)
    job_id = analyzed_job["job_id"]

    updated = update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text="Administer and maintain production Linux servers.",
        classification="required",
        category="technical_skill",
        categories=["technical_skill", "responsibility"],
        skill_tags=["linux", "system_administration"],
        user_notes="Confirmed from the job description.",
        mark_reviewed=True,
    )

    saved_analysis = get_job_analysis(workspace, job_id)
    saved = _first_requirement(saved_analysis)

    assert updated["review_status"] == "reviewed"
    assert saved["text"] == "Administer and maintain production Linux servers."
    assert saved["classification"] == "required"
    assert saved["category"] == "technical_skill"
    assert saved["categories"] == ["technical_skill", "responsibility"]
    assert saved["skill_tags"] == ["linux", "system_administration"]
    assert saved["user_notes"] == "Confirmed from the job description."
    assert saved_analysis["analysis_status"] == "draft_needs_review"


def test_editing_requirement_resets_review_status(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    requirement = _first_requirement(analyzed_job)
    job_id = analyzed_job["job_id"]

    update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text=requirement["text"],
        classification=requirement["classification"],
        category=requirement["category"],
        categories=requirement["categories"],
        skill_tags=requirement["skill_tags"],
        mark_reviewed=True,
    )

    update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text="Updated requirement wording.",
        classification="required",
        category="technical_skill",
        categories=["technical_skill"],
        skill_tags=["linux"],
    )

    saved = _first_requirement(get_job_analysis(workspace, job_id))

    assert saved["review_status"] == "needs_review"


def test_classification_conflict_requires_explicit_resolution(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    job_id = analyzed_job["job_id"]
    requirement = _first_requirement(analyzed_job)
    analysis_path = workspace / "job-postings" / "analyzed" / f"{job_id}.yaml"

    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))
    analysis["requirements"][0]["classification_conflict"] = True
    analysis_path.write_text(
        yaml.safe_dump(analysis, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text=requirement["text"],
        classification="required",
        category=requirement["category"],
        categories=requirement["categories"],
        skill_tags=requirement["skill_tags"],
        mark_reviewed=True,
        resolve_conflict=False,
    )

    saved = _first_requirement(get_job_analysis(workspace, job_id))
    assert saved["classification_conflict"] is True

    with pytest.raises(ValueError, match="unresolved classification conflict"):
        approve_job_analysis(workspace, job_id)

    update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text=requirement["text"],
        classification="required",
        category=requirement["category"],
        categories=requirement["categories"],
        skill_tags=requirement["skill_tags"],
        mark_reviewed=True,
        resolve_conflict=True,
    )

    saved = _first_requirement(get_job_analysis(workspace, job_id))
    assert saved["classification_conflict"] is False


@pytest.mark.parametrize(
    ("field_values", "message"),
    [
        (
            {
                "classification": "maybe",
                "category": "technical_skill",
                "categories": ["technical_skill"],
                "skill_tags": ["linux"],
            },
            "Invalid classification",
        ),
        (
            {
                "classification": "required",
                "category": "made_up",
                "categories": ["technical_skill"],
                "skill_tags": ["linux"],
            },
            "Invalid category",
        ),
        (
            {
                "classification": "required",
                "category": "technical_skill",
                "categories": ["made_up"],
                "skill_tags": ["linux"],
            },
            "Invalid categories entry",
        ),
        (
            {
                "classification": "required",
                "category": "technical_skill",
                "categories": ["technical_skill"],
                "skill_tags": ["not a valid tag"],
            },
            "Invalid skill tags entry",
        ),
    ],
)
def test_update_requirement_rejects_invalid_values(
    workspace: Path,
    analyzed_job: dict,
    field_values: dict,
    message: str,
) -> None:
    requirement = _first_requirement(analyzed_job)

    with pytest.raises(ValueError, match=message):
        update_job_requirement(
            workspace,
            analyzed_job["job_id"],
            requirement["requirement_id"],
            text="A valid requirement.",
            **field_values,
        )


def test_update_requirement_rejects_unknown_requirement(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    with pytest.raises(ValueError, match="Requirement not found"):
        update_job_requirement(
            workspace,
            analyzed_job["job_id"],
            "REQ-AAAAAAAAAA",
            text="Unknown requirement.",
            classification="required",
            category="technical_skill",
            categories=["technical_skill"],
            skill_tags=["linux"],
        )


def test_update_requirement_rejects_invalid_requirement_id(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    with pytest.raises(ValueError, match="Invalid requirement ID"):
        update_job_requirement(
            workspace,
            analyzed_job["job_id"],
            "../outside",
            text="Invalid ID.",
            classification="required",
            category="technical_skill",
            categories=["technical_skill"],
            skill_tags=["linux"],
        )


def test_analysis_cannot_be_approved_until_all_requirements_reviewed(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    job_id = analyzed_job["job_id"]
    requirement = _first_requirement(analyzed_job)

    update_job_requirement(
        workspace,
        job_id,
        requirement["requirement_id"],
        text=requirement["text"],
        classification="required",
        category=requirement["category"],
        categories=requirement["categories"],
        skill_tags=requirement["skill_tags"],
        mark_reviewed=True,
    )

    with pytest.raises(ValueError, match="still needs review"):
        approve_job_analysis(workspace, job_id)


def test_approval_updates_analysis_and_posting_metadata(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    job_id = analyzed_job["job_id"]

    for requirement in analyzed_job["requirements"]:
        update_job_requirement(
            workspace,
            job_id,
            requirement["requirement_id"],
            text=requirement["text"],
            classification=requirement["classification"],
            category=requirement["category"],
            categories=requirement["categories"],
            skill_tags=requirement["skill_tags"],
            user_notes=requirement.get("user_notes", ""),
            mark_reviewed=True,
        )

    approved = approve_job_analysis(workspace, job_id)

    metadata_path = workspace / "job-postings" / "incoming" / job_id / "posting.yaml"
    metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))

    assert approved["analysis_status"] == "reviewed"
    assert metadata["analysis_status"] == "reviewed"


def test_approval_rejects_empty_requirement_list(
    workspace: Path,
    analyzed_job: dict,
) -> None:
    job_id = analyzed_job["job_id"]
    analysis_path = workspace / "job-postings" / "analyzed" / f"{job_id}.yaml"

    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))
    analysis["requirements"] = []
    analysis["requirement_count"] = 0
    analysis_path.write_text(
        yaml.safe_dump(analysis, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="at least one requirement"):
        approve_job_analysis(workspace, job_id)


def _make_client(root: Path) -> TestClient:
    from resumeforge.initialization import initialize_workspace

    initialize_workspace(root)
    client = TestClient(create_app(root))

    response = client.get("/")
    assert response.status_code == 200

    csrf_token = client.cookies.get("resumeforge_csrf")
    assert csrf_token
    client.headers["X-CSRF-Token"] = csrf_token

    return client


def _import_job(client: TestClient) -> str:
    response = client.post(
        "/jobs/import",
        data={
            "title": "Systems Administrator",
            "company": "Example Organization",
            "location": "Remote",
            "pasted_text": (
                "Responsibilities\n"
                "- Administer Linux servers.\n"
                "- Maintain Windows Server infrastructure.\n\n"
                "Required qualifications\n"
                "- 3+ years of systems administration experience.\n"
                "- Experience with Linux and networking.\n"
            ),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    return response.headers["location"].removeprefix("/jobs/")


def test_job_detail_displays_editable_requirement_controls(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    job_id = _import_job(client)

    response = client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )
    assert response.status_code == 303

    detail = client.get(f"/jobs/{job_id}")

    assert detail.status_code == 200
    assert "Requirement wording" in detail.text
    assert 'name="classification"' in detail.text
    assert 'name="category"' in detail.text
    assert 'name="categories"' in detail.text
    assert 'name="skill_tags"' in detail.text
    assert 'name="mark_reviewed"' in detail.text
    assert "Approve requirement analysis" in detail.text


def test_web_requirement_update_and_approval_workflow(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    job_id = _import_job(client)

    client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )

    analysis = get_job_analysis(tmp_path, job_id)

    for requirement in analysis["requirements"]:
        response = client.post(
            f"/jobs/{job_id}/requirements/{requirement['requirement_id']}/update",
            data={
                "text": requirement["text"],
                "classification": requirement["classification"],
                "category": requirement["category"],
                "categories": ",".join(requirement["categories"]),
                "skill_tags": ",".join(requirement["skill_tags"]),
                "user_notes": "Reviewed in browser test.",
                "mark_reviewed": "true",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303

    approval = client.post(
        f"/jobs/{job_id}/approve",
        data={"confirm_approval": "true"},
        follow_redirects=False,
    )

    assert approval.status_code == 303

    saved_analysis = get_job_analysis(tmp_path, job_id)
    assert saved_analysis["analysis_status"] == "reviewed"
    assert all(item["review_status"] == "reviewed" for item in saved_analysis["requirements"])

    detail = client.get(f"/jobs/{job_id}")
    assert detail.status_code == 200
    assert "Analysis approved." in detail.text
    assert "Generate match report" in detail.text

    first = _first_requirement(saved_analysis)
    edited = client.post(
        f"/jobs/{job_id}/requirements/{first['requirement_id']}/update",
        data={
            "text": "Edited after approval.",
            "classification": first["classification"],
            "category": first["category"],
            "categories": ",".join(first["categories"]),
            "skill_tags": ",".join(first["skill_tags"]),
        },
        follow_redirects=False,
    )
    assert edited.status_code == 303
    pending_detail = client.get(f"/jobs/{job_id}")
    assert "Needs review" in pending_detail.text
    assert "Analysis approval required." in pending_detail.text


def test_web_approval_rejects_unreviewed_requirements(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    job_id = _import_job(client)

    client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )

    response = client.post(
        f"/jobs/{job_id}/approve",
        data={"confirm_approval": "true"},
    )

    assert response.status_code == 400
    assert "still needs review" in response.text


def test_web_requirement_update_rejects_invalid_classification(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    job_id = _import_job(client)

    client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )

    analysis = get_job_analysis(tmp_path, job_id)
    requirement = _first_requirement(analysis)

    response = client.post(
        f"/jobs/{job_id}/requirements/{requirement['requirement_id']}/update",
        data={
            "text": requirement["text"],
            "classification": "not-valid",
            "category": requirement["category"],
            "categories": ",".join(requirement["categories"]),
            "skill_tags": ",".join(requirement["skill_tags"]),
        },
    )

    assert response.status_code == 400
    assert "Invalid classification" in response.text


def test_editing_analysis_preserves_but_stales_existing_match_report(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path)
    job_id = _import_job(client)

    client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )

    analysis = get_job_analysis(tmp_path, job_id)

    for requirement in analysis["requirements"]:
        update_job_requirement(
            tmp_path,
            job_id,
            requirement["requirement_id"],
            text=requirement["text"],
            classification=requirement["classification"],
            category=requirement["category"],
            categories=requirement["categories"],
            skill_tags=requirement["skill_tags"],
            mark_reviewed=True,
        )

    approve_job_analysis(tmp_path, job_id)

    match_response = client.post(
        f"/jobs/{job_id}/match",
        follow_redirects=False,
    )
    assert match_response.status_code == 303

    reviewed_response = client.post(
        f"/jobs/{job_id}/match/review",
        follow_redirects=False,
    )
    assert reviewed_response.status_code == 303

    report_path = tmp_path / "job-postings" / "matches" / f"{job_id}.yaml"
    original_report = report_path.read_bytes()
    assert yaml.safe_load(original_report)["review_status"] == "reviewed"

    current_analysis = get_job_analysis(tmp_path, job_id)
    requirement = _first_requirement(current_analysis)

    update_job_requirement(
        tmp_path,
        job_id,
        requirement["requirement_id"],
        text="A materially revised requirement.",
        classification=requirement["classification"],
        category=requirement["category"],
        categories=requirement["categories"],
        skill_tags=requirement["skill_tags"],
        mark_reviewed=True,
    )

    # Reapprove to demonstrate that the old report remains stale even
    # after the analysis passes its review gate again.
    current_analysis = get_job_analysis(tmp_path, job_id)

    for item in current_analysis["requirements"]:
        if item["review_status"] != "reviewed":
            update_job_requirement(
                tmp_path,
                job_id,
                item["requirement_id"],
                text=item["text"],
                classification=item["classification"],
                category=item["category"],
                categories=item["categories"],
                skill_tags=item["skill_tags"],
                mark_reviewed=True,
            )

    approve_job_analysis(tmp_path, job_id)

    assert report_path.read_bytes() == original_report

    detail = client.get(f"/jobs/{job_id}")

    assert detail.status_code == 200
    assert "Existing match report is stale." in detail.text
    assert "Replace stale match report" in detail.text
    assert "Historical match report — stale." in detail.text

    stale_review = client.post(
        f"/jobs/{job_id}/match/review",
        follow_redirects=False,
    )
    assert stale_review.status_code == 409
    assert "report is stale" in stale_review.text
    assert report_path.read_bytes() == original_report

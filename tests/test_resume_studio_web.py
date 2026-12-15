"""Tests for the Resume Studio web interface."""

import re
from pathlib import Path

import pytest
import yaml

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from resumeforge.initialization import initialize_workspace
from resumeforge.services.jobs import approve_job_analysis
from resumeforge.services.matching import match_job_posting
from resumeforge.web.app import create_app


def make_client(root: Path) -> TestClient:
    """Create a test client with an initialized workspace and CSRF token."""
    initialize_workspace(root)
    client = TestClient(create_app(root))

    response = client.get("/")
    assert response.status_code == 200

    csrf_token = client.cookies.get("resumeforge_csrf")
    assert csrf_token

    client.headers["X-CSRF-Token"] = csrf_token
    return client


def import_job(client: TestClient) -> str:
    """Import a small job posting and return its generated job ID."""
    response = client.post(
        "/jobs/import",
        data={
            "title": "Systems Administrator",
            "company": "Example Systems",
            "location": "Remote",
            "url": "https://example.com/jobs/sysadmin",
            "pasted_text": (
                "Responsibilities\n"
                "- Maintain Linux systems.\n"
                "- Support Python automation.\n\n"
                "Requirements\n"
                "- Experience administering Linux systems.\n"
                "- Experience with Python.\n"
            ),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    return response.headers["location"].removeprefix("/jobs/")


def prepare_approved_job_sources(
    client: TestClient,
    root: Path,
    job_id: str,
) -> None:
    """Create an approved analysis and explicitly reviewed match report."""
    analyze_response = client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )
    assert analyze_response.status_code == 303

    analysis_path = root / "job-postings" / "analyzed" / f"{job_id}.yaml"
    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))

    for requirement in analysis["requirements"]:
        requirement["review_status"] = "reviewed"
        requirement["classification_conflict"] = False

    analysis["analysis_status"] = "draft_needs_review"
    analysis_path.write_text(
        yaml.safe_dump(analysis, sort_keys=False),
        encoding="utf-8",
    )

    approve_job_analysis(root, job_id)
    match_job_posting(root, job_id)

    review_response = client.post(
        f"/jobs/{job_id}/match/review",
        follow_redirects=False,
    )
    assert review_response.status_code == 303


def create_priority_plan_with_archive(
    client: TestClient,
    root: Path,
    job_id: str,
    *,
    acknowledged: bool,
) -> dict:
    """Create a current priority plan containing one archived requirement."""
    prepare_approved_job_sources(client, root, job_id)

    response = client.post(
        f"/resumes/{job_id}/priorities/create",
        follow_redirects=False,
    )
    assert response.status_code == 303

    priority_path = root / "job-postings" / "priorities" / f"{job_id}.yaml"
    plan = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    plan["archived_requirements"] = [
        {
            "requirement_id": "REQ-ARCHIVED-999",
            "text": "Maintain a legacy infrastructure platform.",
            "classification": "required",
            "priority": "medium",
            "priority_notes": "",
            "acknowledged": acknowledged,
            "archived_at": "2026-12-14T12:00:00+00:00",
            "archive_reason": "removed_from_current_source",
        }
    ]

    priority_path.write_text(
        yaml.safe_dump(plan, sort_keys=False),
        encoding="utf-8",
    )

    return plan


def get_priority_review_checkbox(response_text: str) -> str:
    """Extract the main priority-review checkbox markup."""
    match = re.search(
        r'<input\b(?=[^>]*\bname="mark_priorities_reviewed")[^>]*>',
        response_text,
    )

    assert match is not None
    return match.group(0)


def test_resume_studio_index_loads_without_jobs(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    response = client.get("/resumes/")

    assert response.status_code == 200
    assert "Resume Studio" in response.text
    assert "No job postings yet" in response.text
    assert "/jobs/import" in response.text


def test_dashboard_links_to_resume_studio(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/resumes/"' in response.text
    assert "Resume Studio" in response.text


def test_main_navigation_includes_resume_studio(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    response = client.get("/career/")

    assert response.status_code == 200
    assert 'href="/resumes/"' in response.text


def test_resume_studio_lists_imported_jobs(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.get("/resumes/")

    assert response.status_code == 200
    assert "Systems Administrator" in response.text
    assert f"/resumes/{job_id}" in response.text


def test_resume_studio_detail_displays_workflow_sections(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.get(f"/resumes/{job_id}")

    assert response.status_code == 200
    assert "Career record selection" in response.text
    assert "Requirement priorities" in response.text
    assert "Tailoring plan" in response.text
    assert "Generate documents" in response.text
    assert "Create selection draft" in response.text


def test_resume_studio_detail_rejects_unknown_job(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    response = client.get("/resumes/not-a-valid-job-id")

    assert response.status_code == 400


def test_selection_creation_requires_match_report(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(f"/resumes/{job_id}/selection/create")

    assert response.status_code == 400
    assert not (tmp_path / "job-postings" / "selections" / f"{job_id}.yaml").exists()


def test_priority_creation_requires_reviewed_job_sources(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(f"/resumes/{job_id}/priorities/create")

    assert response.status_code == 400
    assert not (tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml").exists()


def test_tailoring_creation_requires_approved_selection_and_priorities(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(f"/resumes/{job_id}/tailoring/create")

    assert response.status_code == 400
    assert not (tmp_path / "job-postings" / "tailoring" / f"{job_id}.yaml").exists()


def test_standard_generation_requires_approved_selection(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(
        f"/resumes/{job_id}/generate/standard",
        data={
            "profile_id": "general",
            "formats": "markdown",
        },
    )

    assert response.status_code == 400
    assert not (tmp_path / "output" / "resumes" / job_id / "manifest.yaml").exists()


def test_tailored_generation_requires_approved_plan(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(
        f"/resumes/{job_id}/generate/tailored",
        data={
            "profile_id": "general",
            "formats": "markdown",
        },
    )

    assert response.status_code == 400
    assert not (tmp_path / "output" / "resumes" / job_id / "tailoring-manifest.yaml").exists()


def test_unknown_generation_review_type_returns_404(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(f"/resumes/{job_id}/review/unknown")

    assert response.status_code == 404


def test_unknown_human_review_type_returns_404(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    response = client.post(f"/resumes/{job_id}/human-review/unknown")

    assert response.status_code == 404


def test_priority_plan_is_grouped_and_notes_are_optional(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    priority_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    priority_path.parent.mkdir(parents=True, exist_ok=True)

    priority_path.write_text(
        yaml.safe_dump(
            {
                "prioritization_version": 1,
                "job_id": job_id,
                "review_status": "needs_user_review",
                "requirements": [
                    {
                        "requirement_id": "REQ-001",
                        "text": "Administer Linux systems.",
                        "classification": "required",
                        "priority": "high",
                        "initial_priority": "high",
                        "match_classification": "strong",
                        "priority_review_status": "needs_review",
                        "priority_notes": "",
                    },
                    {
                        "requirement_id": "REQ-002",
                        "text": "Support Python automation.",
                        "classification": "preferred",
                        "priority": "medium",
                        "initial_priority": "medium",
                        "match_classification": "partial",
                        "priority_review_status": "needs_review",
                        "priority_notes": "",
                    },
                    {
                        "requirement_id": "REQ-003",
                        "text": "Communicate technical findings.",
                        "classification": "inferred",
                        "priority": "low",
                        "initial_priority": "low",
                        "match_classification": "potential",
                        "priority_review_status": "needs_review",
                        "priority_notes": "",
                    },
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    response = client.get(f"/resumes/{job_id}")

    assert response.status_code == 200
    assert "<details" in response.text
    assert "Required" in response.text
    assert "Preferred" in response.text
    assert "Inferred" in response.text
    assert "0 of 3" in response.text
    assert "Optional notes" in response.text
    assert "You can save changes without" in response.text


def test_priority_save_displays_confirmation_and_persists_changes(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    priority_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    priority_path.parent.mkdir(parents=True, exist_ok=True)

    priority_path.write_text(
        yaml.safe_dump(
            {
                "prioritization_version": 1,
                "job_id": job_id,
                "review_status": "needs_user_review",
                "requirements": [
                    {
                        "requirement_id": "REQ-001",
                        "text": "Administer Linux systems.",
                        "classification": "required",
                        "priority": "high",
                        "initial_priority": "high",
                        "match_classification": "strong",
                        "priority_review_status": "needs_review",
                        "priority_notes": "",
                    },
                    {
                        "requirement_id": "REQ-002",
                        "text": "Support Python automation.",
                        "classification": "preferred",
                        "priority": "medium",
                        "initial_priority": "medium",
                        "match_classification": "partial",
                        "priority_review_status": "needs_review",
                        "priority_notes": "",
                    },
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    response = client.post(
        f"/resumes/{job_id}/priorities/update",
        data={
            "priority_REQ-001": "medium",
            "priority_notes_REQ-001": "",
            "priority_REQ-002": "high",
            "priority_notes_REQ-002": "",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/resumes/{job_id}?saved=priorities-saved"

    detail = client.get(response.headers["location"])

    assert detail.status_code == 200
    assert "Priority changes saved." in detail.text

    stored = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    assert stored["review_status"] == "needs_user_review"
    assert stored["requirements"][0]["priority"] == "medium"
    assert stored["requirements"][1]["priority"] == "high"
    assert all(item["priority_review_status"] == "needs_review" for item in stored["requirements"])


def test_priority_review_completion_displays_confirmation(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    prepare_approved_job_sources(client, tmp_path, job_id)

    create_response = client.post(
        f"/resumes/{job_id}/priorities/create",
        follow_redirects=False,
    )
    assert create_response.status_code == 303

    priority_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    plan = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    form_data = {
        "mark_priorities_reviewed": "on",
    }
    for item in plan["requirements"]:
        requirement_id = item["requirement_id"]
        form_data[f"priority_{requirement_id}"] = item["priority"]
        form_data[f"priority_notes_{requirement_id}"] = ""

    response = client.post(
        f"/resumes/{job_id}/priorities/update",
        data=form_data,
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == (f"/resumes/{job_id}?saved=priorities-reviewed")

    detail = client.get(response.headers["location"])

    assert detail.status_code == 200
    assert "Priority plan saved and marked reviewed." in detail.text

    stored = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    assert stored["review_status"] == "reviewed"
    assert all(item["priority_review_status"] == "reviewed" for item in stored["requirements"])


def test_archive_acknowledgment_enables_priority_review(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    create_priority_plan_with_archive(
        client,
        tmp_path,
        job_id,
        acknowledged=False,
    )

    initial = client.get(f"/resumes/{job_id}")

    assert initial.status_code == 200

    checkbox = get_priority_review_checkbox(initial.text)

    assert 'data-priority-source-current="true"' in checkbox
    assert "disabled" in checkbox
    assert "data-archive-acknowledgment" in initial.text

    # Acknowledge the archived requirement without marking the
    # current requirements reviewed yet.
    save_response = client.post(
        f"/resumes/{job_id}/priorities/update",
        data={
            "acknowledge_archived_REQ-ARCHIVED-999": "on",
        },
        follow_redirects=False,
    )

    assert save_response.status_code == 303

    refreshed = client.get(f"/resumes/{job_id}")

    assert refreshed.status_code == 200

    checkbox = get_priority_review_checkbox(refreshed.text)

    assert 'data-priority-source-current="true"' in checkbox
    assert "disabled" not in checkbox

    plan_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    stored = yaml.safe_load(plan_path.read_text(encoding="utf-8"))

    assert stored["archived_requirements"][0]["acknowledged"] is True
    assert stored["review_status"] == "needs_user_review"

    # The client-side listener is present to handle the same transition
    # immediately, without requiring a page reload.
    assert "updateReviewAvailability" in refreshed.text
    assert "addEventListener(" in refreshed.text


def test_stale_priority_source_keeps_review_checkbox_disabled(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    create_priority_plan_with_archive(
        client,
        tmp_path,
        job_id,
        acknowledged=True,
    )

    priority_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    plan = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    # Simulate a plan whose approved-source fingerprint no longer matches.
    plan["source_match_report_fingerprint"] = "stale-test-fingerprint"

    priority_path.write_text(
        yaml.safe_dump(plan, sort_keys=False),
        encoding="utf-8",
    )

    response = client.get(f"/resumes/{job_id}")

    assert response.status_code == 200

    checkbox = get_priority_review_checkbox(response.text)

    assert 'data-priority-source-current="false"' in checkbox
    assert "disabled" in checkbox

    assert "Priority plan is out of date." in response.text


def test_priority_review_rejects_unacknowledged_archive_submission(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    plan = create_priority_plan_with_archive(
        client,
        tmp_path,
        job_id,
        acknowledged=False,
    )

    form_data = {
        "mark_priorities_reviewed": "on",
    }

    for item in plan["requirements"]:
        requirement_id = item["requirement_id"]
        form_data[f"priority_{requirement_id}"] = item["priority"]
        form_data[f"priority_notes_{requirement_id}"] = ""

    # Deliberately omit the archive acknowledgment, simulating
    # a client that submits the form without following the UI rules.
    response = client.post(
        f"/resumes/{job_id}/priorities/update",
        data=form_data,
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert "Acknowledge every archived requirement" in response.text

    priority_path = tmp_path / "job-postings" / "priorities" / f"{job_id}.yaml"
    stored = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    assert stored["review_status"] == "needs_user_review"
    assert stored["archived_requirements"][0]["acknowledged"] is False

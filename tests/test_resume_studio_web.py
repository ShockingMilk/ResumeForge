"""Tests for the Resume Studio web interface."""

from pathlib import Path

import pytest
import yaml

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from resumeforge.initialization import initialize_workspace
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
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    response = client.post(
        f"/resumes/{job_id}/priorities/update",
        data={
            "priority_REQ-001": "high",
            "priority_notes_REQ-001": "",
            "mark_priorities_reviewed": "true",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/resumes/{job_id}?saved=priorities-reviewed"

    detail = client.get(response.headers["location"])

    assert detail.status_code == 200
    assert "Priority plan saved and marked reviewed." in detail.text

    stored = yaml.safe_load(priority_path.read_text(encoding="utf-8"))

    assert stored["review_status"] == "reviewed"
    assert stored["requirements"][0]["priority_review_status"] == "reviewed"

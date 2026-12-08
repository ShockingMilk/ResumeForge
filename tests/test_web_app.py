"""Tests for the optional local ResumeForge web interface."""

import re
from pathlib import Path

import pytest
import yaml

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from resumeforge.initialization import initialize_workspace
from resumeforge.services.career import create_career_record
from resumeforge.web.app import create_app


def make_client(root: Path) -> TestClient:
    """Create an initialized test client with a valid CSRF token."""
    initialize_workspace(root)
    client = TestClient(create_app(root))

    response = client.get("/")
    assert response.status_code == 200

    csrf_token = client.cookies.get("resumeforge_csrf")
    assert csrf_token

    client.headers["X-CSRF-Token"] = csrf_token
    return client


def _import_job(client: TestClient) -> str:
    """Import a small job posting and return its job ID."""
    posting_text = (
        "Responsibilities\n"
        "- Build and maintain Python applications.\n"
        "- Work with Linux systems.\n\n"
        "Requirements\n"
        "- 3+ years of Python experience.\n"
        "- Experience with Linux systems.\n"
    )

    response = client.post(
        "/jobs/import",
        data={
            "title": "Software Engineer",
            "company": "Example Systems",
            "location": "Remote",
            "url": "https://example.com/jobs/software-engineer",
            "pasted_text": posting_text,
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    return response.headers["location"].removeprefix("/jobs/")


def _mark_job_analysis_reviewed(root: Path, job_id: str) -> Path:
    """Mark an imported job analysis and its requirements as reviewed.

    This helper simulates the result of a user's explicit review so the
    matching route can be tested without changing the matching engine.
    """
    postings_root = root / "job-postings"

    for path in postings_root.rglob("*.yaml"):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue

        if (
            not isinstance(data, dict)
            or data.get("job_id") != job_id
            or "analysis_version" not in data
        ):
            continue

        data["analysis_status"] = "reviewed"

        for requirement in data.get("requirements", []):
            requirement["review_status"] = "reviewed"
            requirement["classification_conflict"] = False

            if requirement.get("classification") not in {
                "required",
                "preferred",
                "inferred",
            }:
                requirement["classification"] = "required"

        path.write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        return path

    raise AssertionError(f"Reviewed analysis file not found for {job_id}")


def test_dashboard_loads_for_uninitialized_workspace(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(tmp_path))

    response = client.get("/")

    assert response.status_code == 200
    assert "ResumeForge" in response.text
    assert "Needs setup" in response.text
    assert "resumeforge init" in response.text


def test_dashboard_shows_initialized_workspace(
    tmp_path: Path,
) -> None:
    initialize_workspace(tmp_path)
    client = TestClient(create_app(tmp_path))

    response = client.get("/")

    assert response.status_code == 200
    assert "Initialized" in response.text
    assert "Present" in response.text
    assert "Complete" in response.text
    assert str(tmp_path.resolve()) in response.text
    assert "Career Library" in response.text
    assert "Job Workspace" in response.text


def test_health_endpoint_reports_uninitialized_workspace(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(tmp_path))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "workspace_initialized": False,
        "profile_exists": False,
        "schemas_complete": False,
        "missing_schemas": response.json()["missing_schemas"],
    }
    assert response.json()["missing_schemas"]


def test_health_endpoint_reports_initialized_workspace(
    tmp_path: Path,
) -> None:
    initialize_workspace(tmp_path)
    client = TestClient(create_app(tmp_path))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["workspace_initialized"] is True
    assert response.json()["profile_exists"] is True
    assert response.json()["schemas_complete"] is True
    assert response.json()["missing_schemas"] == []


def test_local_stylesheet_is_served(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(tmp_path))

    response = client.get("/static/css/app.css")

    assert response.status_code == 200
    assert ":root" in response.text
    assert "color-scheme" in response.text
    assert "requirement-card" in response.text


def test_career_library_loads(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/career/")

    assert response.status_code == 200
    assert "Career Library" in response.text
    assert "Employment" in response.text
    assert "Skill" in response.text


def test_career_record_form_loads(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/career/new/skill")

    assert response.status_code == 200
    assert "New Skill" in response.text
    assert 'name="name"' in response.text
    assert 'name="proficiency"' in response.text


def test_career_record_can_be_created_and_viewed(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/career/new/skill",
        data={
            "name": "Python",
            "category": "Programming",
            "proficiency": "advanced",
            "years_experience": "5",
            "last_used": "2026-01",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/career/")

    detail = client.get(response.headers["location"])

    assert detail.status_code == 200
    assert "Python" in detail.text
    assert "Advanced" in detail.text
    assert "Unverified" in detail.text
    assert "Private" in detail.text


def test_skill_verification_is_explicit_persistent_and_reversible(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    created = create_career_record(tmp_path, "skill", {"name": "Python"})
    skill_id = created["record"]["record_id"]

    listing = client.get("/career/")
    detail = client.get(f"/career/{skill_id}")
    assert "Unverified" in listing.text
    assert "Unverified" in detail.text
    assert 'name="verified" value="true"' in detail.text

    browser_form = re.search(
        r'<form[^>]*method="([^"]+)"[^>]*action="([^"]+)"',
        detail.text,
    )
    assert browser_form is not None
    method, action = browser_form.groups()
    assert method.lower() == "post"
    assert action == f"/career/{skill_id}/verification"

    verified = client.post(
        action,
        data={"verified": "true"},
        follow_redirects=True,
    )
    assert verified.status_code == 200
    assert verified.url.path == f"/career/{skill_id}"

    # A separate request reloads the record from its local YAML file.
    reloaded = client.get(f"/career/{skill_id}")
    assert "User Confirmed" in reloaded.text
    assert 'name="verified" value="false"' in reloaded.text
    assert "User Confirmed" in client.get("/career/").text

    reversed_decision = client.post(
        action,
        data={"verified": "false"},
        follow_redirects=True,
    )
    assert reversed_decision.status_code == 200
    assert "Unverified" in reversed_decision.text
    stored = yaml.safe_load(created["path"].read_text(encoding="utf-8"))
    assert stored["verification_status"] == "unverified"


def test_career_record_creation_rejects_invalid_choice(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/career/new/skill",
        data={
            "name": "Python",
            "proficiency": "wizard",
        },
    )

    assert response.status_code == 400
    assert "Please correct the following" in response.text


def test_unknown_career_record_type_returns_404(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/career/new/not-a-record-type")

    assert response.status_code == 404


def test_unknown_career_record_returns_404(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/career/not-a-real-record")

    assert response.status_code == 404


def test_job_workspace_loads(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/jobs/")

    assert response.status_code == 200
    assert "Job Workspace" in response.text
    assert "No job postings yet" in response.text


def test_job_import_form_loads(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/jobs/import")

    assert response.status_code == 200
    assert "Import a job posting" in response.text
    assert 'name="pasted_text"' in response.text


def test_job_posting_can_be_imported_and_analyzed(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    posting_text = (
        "Responsibilities\n"
        "- Build and maintain Python applications.\n"
        "- Work with Linux systems.\n\n"
        "Requirements\n"
        "- 3+ years of Python experience.\n"
        "- Experience with Linux systems.\n"
    )

    response = client.post(
        "/jobs/import",
        data={
            "title": "Software Engineer",
            "company": "Example Systems",
            "location": "Remote",
            "url": "https://example.com/jobs/software-engineer",
            "pasted_text": posting_text,
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    detail_url = response.headers["location"]
    assert detail_url.startswith("/jobs/")

    job_id = detail_url.removeprefix("/jobs/")
    source_path = tmp_path / "job-postings" / "incoming" / job_id / "source.txt"

    assert source_path.is_file()
    assert source_path.read_text(encoding="utf-8") == posting_text

    detail_before_analysis = client.get(detail_url)

    assert detail_before_analysis.status_code == 200
    assert "Example Systems" in detail_before_analysis.text
    assert "Analyze posting" in detail_before_analysis.text

    analyze_response = client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )

    assert analyze_response.status_code == 303
    assert analyze_response.headers["location"] == detail_url

    detail_after_analysis = client.get(detail_url)

    assert detail_after_analysis.status_code == 200
    assert "Draft — needs review." in detail_after_analysis.text
    assert "Requirement analysis" in detail_after_analysis.text
    assert "REQUIREMENT" in detail_after_analysis.text.upper()


def test_job_import_requires_title_and_description(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/jobs/import",
        data={
            "title": "",
            "pasted_text": "",
        },
    )

    assert response.status_code == 400
    assert "Job title is required." in response.text
    assert "Paste the job description" in response.text


def test_job_detail_rejects_invalid_job_id(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/jobs/../../outside")

    assert response.status_code in {400, 404}


def test_matching_is_unavailable_until_analysis_is_reviewed(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = _import_job(client)

    analyze_response = client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )
    assert analyze_response.status_code == 303

    detail = client.get(f"/jobs/{job_id}")

    assert detail.status_code == 200
    assert "Matching is not available yet" in detail.text
    assert "Generate match report" not in detail.text

    match_response = client.post(f"/jobs/{job_id}/match")

    assert match_response.status_code == 400
    assert "has not been approved" in match_response.text


def test_match_report_can_be_generated_displayed_and_explicitly_overwritten(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = _import_job(client)

    analyze_response = client.post(
        f"/jobs/{job_id}/analyze",
        follow_redirects=False,
    )
    assert analyze_response.status_code == 303

    _mark_job_analysis_reviewed(tmp_path, job_id)

    skill_result = create_career_record(
        tmp_path,
        "skill",
        {
            "name": "Python",
            "category": "Programming",
            "proficiency": "advanced",
            "years_experience": 5,
            "last_used": "2026-01",
        },
    )

    detail_before_matching = client.get(f"/jobs/{job_id}")

    assert detail_before_matching.status_code == 200
    assert "Generate match report" in detail_before_matching.text

    match_response = client.post(
        f"/jobs/{job_id}/match",
        follow_redirects=False,
    )

    assert match_response.status_code == 303
    assert match_response.headers["location"] == f"/jobs/{job_id}"

    report_path = tmp_path / "job-postings" / "matches" / f"{job_id}.yaml"

    assert report_path.is_file()

    original_report_bytes = report_path.read_bytes()
    original_report = yaml.safe_load(original_report_bytes.decode("utf-8"))

    assert original_report["job_id"] == job_id
    assert original_report["matching_method"] == "deterministic_rules"
    assert original_report["review_status"] == "needs_user_review"
    assert "summary" in original_report
    assert "requirements" in original_report

    detail_after_matching = client.get(f"/jobs/{job_id}")

    assert detail_after_matching.status_code == 200
    assert "Match report" in detail_after_matching.text
    assert "Report summary" in detail_after_matching.text
    assert "needs review" in detail_after_matching.text
    assert "Mark match report reviewed" in detail_after_matching.text
    assert 'name="overwrite"' in detail_after_matching.text
    assert "not verified qualifications" in detail_after_matching.text

    review_response = client.post(
        f"/jobs/{job_id}/match/review",
        follow_redirects=False,
    )
    assert review_response.status_code == 303
    assert review_response.headers["location"] == f"/jobs/{job_id}#match-report"

    reviewed_report = yaml.safe_load(report_path.read_text(encoding="utf-8"))
    assert reviewed_report["review_status"] == "reviewed"
    assert reviewed_report["reviewed_report_sha256"]
    skill_record = yaml.safe_load(skill_result["path"].read_text(encoding="utf-8"))
    assert skill_record["verification_status"] == "unverified"
    reviewed_detail = client.get(f"/jobs/{job_id}")
    assert "Match report — reviewed." in reviewed_detail.text
    assert "You have reviewed this current match report." in reviewed_detail.text

    # Editing report content invalidates the acknowledgment tied to its digest.
    reviewed_report["summary"]["potential"] += 1
    report_path.write_text(
        yaml.safe_dump(reviewed_report, sort_keys=False),
        encoding="utf-8",
    )
    changed_detail = client.get(f"/jobs/{job_id}")
    assert "Match report — needs review." in changed_detail.text
    assert "Mark match report reviewed" in changed_detail.text

    # An ordinary submission must not replace an existing report.
    rejected_overwrite = client.post(
        f"/jobs/{job_id}/match",
        follow_redirects=False,
    )

    assert rejected_overwrite.status_code == 400
    assert "Match report already exists" in rejected_overwrite.text
    assert yaml.safe_load(report_path.read_text(encoding="utf-8"))["review_status"] == "reviewed"

    # Explicit authorization allows regeneration.
    overwrite_response = client.post(
        f"/jobs/{job_id}/match",
        data={"overwrite": "true"},
        follow_redirects=False,
    )

    assert overwrite_response.status_code == 303

    updated_report = yaml.safe_load(report_path.read_text(encoding="utf-8"))

    assert updated_report["job_id"] == job_id
    assert updated_report["review_status"] == "needs_user_review"
    assert "reviewed_report_sha256" not in updated_report
    assert "Match report — needs review." in client.get(f"/jobs/{job_id}").text

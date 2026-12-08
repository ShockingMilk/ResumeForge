"""Security tests for the optional local ResumeForge web interface."""

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from resumeforge.initialization import initialize_workspace
from resumeforge.web.app import create_app
from resumeforge.web.security import DEFAULT_MAX_BODY_BYTES


def make_client(root: Path) -> TestClient:
    """Create a test client with a valid CSRF cookie and header."""
    initialize_workspace(root)
    client = TestClient(create_app(root))

    response = client.get("/")
    assert response.status_code == 200

    csrf_token = client.cookies.get("resumeforge_csrf")
    assert csrf_token

    client.headers["X-CSRF-Token"] = csrf_token
    return client


def test_page_sets_csrf_cookie_and_exposes_form_token(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(tmp_path))

    response = client.get("/")

    assert response.status_code == 200
    assert client.cookies.get("resumeforge_csrf")
    assert 'name="csrf-token"' in response.text
    assert "resumeforge_csrf" in response.cookies or client.cookies.get("resumeforge_csrf")
    assert "SameSite=Strict" in response.headers.get("set-cookie", "")


def test_post_without_csrf_token_is_rejected(
    tmp_path: Path,
) -> None:
    initialize_workspace(tmp_path)
    client = TestClient(create_app(tmp_path))

    # Establish the cookie but deliberately omit the form/header token.
    client.get("/")

    response = client.post(
        "/career/new/skill",
        data={
            "name": "Python",
            "category": "Programming",
            "proficiency": "advanced",
        },
    )

    assert response.status_code == 403
    assert "CSRF validation failed" in response.text


def test_post_with_invalid_csrf_token_is_rejected(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    client.headers["X-CSRF-Token"] = "invalid-token"

    response = client.post(
        "/career/new/skill",
        data={
            "name": "Python",
            "category": "Programming",
            "proficiency": "advanced",
        },
    )

    assert response.status_code == 403


def test_post_with_valid_csrf_token_is_accepted(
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


def test_oversized_request_is_rejected_before_route_processing(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/jobs/import",
        data={
            "title": "Oversized posting",
            "pasted_text": "x" * (DEFAULT_MAX_BODY_BYTES + 1),
        },
    )

    assert response.status_code == 413
    assert "Request body is too large" in response.text


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,unsafe",
        "file:///etc/passwd",
        "//example.com/jobs/123",
        "https://user:password@example.com/jobs/123",
        "https://example.com:invalid/jobs/123",
        "https://example.com/" + ("x" * 2100),
    ],
)
def test_job_import_rejects_unsafe_posting_urls(
    tmp_path: Path,
    url: str,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/jobs/import",
        data={
            "title": "Systems Administrator",
            "url": url,
            "pasted_text": "Maintain Linux systems.",
        },
    )

    assert response.status_code == 400
    assert "valid absolute HTTP or HTTPS URL" in response.text


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/jobs/123",
        "http://jobs.example.org/opening",
    ],
)
def test_job_import_accepts_http_and_https_urls(
    tmp_path: Path,
    url: str,
) -> None:
    client = make_client(tmp_path)

    response = client.post(
        "/jobs/import",
        data={
            "title": "Systems Administrator",
            "company": "Example Systems",
            "url": url,
            "pasted_text": "Maintain Linux systems.",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303

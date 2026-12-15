"""Acceptance tests for the Application Tracker web interface."""

import json
from pathlib import Path

import pytest
import yaml

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from resumeforge.initialization import initialize_workspace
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


def import_job(client: TestClient) -> str:
    """Import a synthetic job posting and return its generated ID."""
    response = client.post(
        "/jobs/import",
        data={
            "title": "Systems Administrator",
            "company": "Example Systems",
            "location": "Remote",
            "url": "https://example.invalid/jobs/systems-administrator",
            "pasted_text": (
                "Responsibilities\n"
                "- Maintain Linux systems.\n"
                "- Support business applications.\n\n"
                "Requirements\n"
                "- Experience with Linux administration.\n"
            ),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    return response.headers["location"].removeprefix("/jobs/")


def create_application(client: TestClient, job_id: str) -> str:
    """Create an application through the web interface."""
    response = client.post(
        "/applications/create",
        data={"job_id": job_id},
        follow_redirects=False,
    )

    assert response.status_code == 303
    return response.headers["location"].removeprefix("/applications/")


def test_application_tracker_is_registered_and_linked_from_dashboard(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    dashboard = client.get("/")
    tracker = client.get("/applications/")

    assert dashboard.status_code == 200
    assert "Application Tracker" in dashboard.text
    assert 'href="/applications/"' in dashboard.text

    assert tracker.status_code == 200
    assert "Your applications" in tracker.text
    assert "Start tracking a job" in tracker.text


def test_imported_job_can_be_created_as_tracked_application(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    tracker = client.get("/applications/")

    assert tracker.status_code == 200
    assert "Systems Administrator" in tracker.text
    assert "Start tracking" in tracker.text

    application_id = create_application(client, job_id)

    detail = client.get(f"/applications/{application_id}")

    assert detail.status_code == 200
    assert application_id in detail.text
    assert "Systems Administrator" in detail.text
    assert "Example Systems" in detail.text
    assert "Application event history" in detail.text


def test_repeated_application_creation_opens_existing_record(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)

    first_id = create_application(client, job_id)

    repeated = client.post(
        "/applications/create",
        data={"job_id": job_id},
        follow_redirects=False,
    )

    assert repeated.status_code == 303
    assert repeated.headers["location"] == f"/applications/{first_id}"


def test_application_status_change_is_persisted_and_recorded(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    response = client.post(
        f"/applications/{application_id}/status",
        data={
            "status": "submitted",
            "note": "Submitted through the company careers portal.",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303

    detail = client.get(f"/applications/{application_id}")

    assert detail.status_code == 200
    assert "Submitted" in detail.text
    assert "Submitted through the company careers portal." in detail.text
    assert "Draft" in detail.text


def test_application_event_can_be_recorded_and_reloaded(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    response = client.post(
        f"/applications/{application_id}/events",
        data={
            "event_type": "interview",
            "occurred_on": "2026-12-15",
            "note": "First-round technical interview scheduled.",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303

    detail = client.get(f"/applications/{application_id}")

    assert detail.status_code == 200
    assert "Interview" in detail.text
    assert "2026-12-15" in detail.text
    assert "First-round technical interview scheduled." in detail.text


def test_invalid_status_and_event_type_are_rejected(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    invalid_status = client.post(
        f"/applications/{application_id}/status",
        data={"status": "hired_by_magic"},
    )

    assert invalid_status.status_code == 400
    assert "Status must be one of" in invalid_status.text

    invalid_event = client.post(
        f"/applications/{application_id}/events",
        data={
            "event_type": "Interview!",
            "note": "Invalid event type.",
        },
    )

    assert invalid_event.status_code == 400
    assert "Event type must begin with a lowercase letter" in invalid_event.text


def test_invalid_application_id_is_rejected(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)

    response = client.get("/applications/../../outside")

    assert response.status_code in {400, 404}


def test_snapshot_can_be_captured_inspected_and_verified(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    captured = client.post(
        f"/applications/{application_id}/snapshots",
        data={"note": "Initial application record."},
        follow_redirects=False,
    )

    assert captured.status_code == 303

    snapshot_url = captured.headers["location"]
    snapshot_id = snapshot_url.rsplit("/", 1)[-1]

    inspected = client.get(snapshot_url)

    assert inspected.status_code == 200
    assert "Snapshot inspection" in inspected.text
    assert snapshot_id in inspected.text
    assert "Initial application record." in inspected.text
    assert "Preserved files" in inspected.text

    verified = client.post(
        f"/applications/{application_id}/verify",
        follow_redirects=False,
    )

    assert verified.status_code == 200
    assert "Integrity verification passed" in verified.text
    assert "Snapshots verified" in verified.text


def test_event_log_integrity_warning_is_visible_in_tracker(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    events_path = tmp_path / "applications" / application_id / "events.jsonl"

    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]

    events[0]["payload"]["initial_status"] = "submitted"

    events_path.write_text(
        json.dumps(events[0]) + "\n",
        encoding="utf-8",
    )

    detail = client.get(f"/applications/{application_id}")

    assert detail.status_code == 200
    assert "Event history integrity warning" in detail.text
    assert "Event hash is invalid" in detail.text

    verification = client.post(
        f"/applications/{application_id}/verify",
    )

    assert verification.status_code == 200
    assert "Integrity verification found issues" in verification.text
    assert "Event hash is invalid" in verification.text


def test_snapshot_tampering_is_reported_by_verification(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path)
    job_id = import_job(client)
    application_id = create_application(client, job_id)

    captured = client.post(
        f"/applications/{application_id}/snapshots",
        data={"note": "Integrity test snapshot."},
        follow_redirects=False,
    )

    assert captured.status_code == 303

    snapshot_id = captured.headers["location"].rsplit("/", 1)[-1]
    snapshot_directory = tmp_path / "applications" / application_id / "snapshots" / snapshot_id
    manifest_path = snapshot_directory / "manifest.yaml"

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    first_entry = manifest["files"][0]
    archived_file = snapshot_directory / "workspace" / Path(first_entry["path"])

    archived_file.write_text(
        "tampered snapshot content",
        encoding="utf-8",
    )

    verification = client.post(
        f"/applications/{application_id}/verify",
    )

    assert verification.status_code == 200
    assert "Integrity verification found issues" in verification.text
    assert "Snapshot file" in verification.text

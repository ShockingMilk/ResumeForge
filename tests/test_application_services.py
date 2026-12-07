"""Tests for shared Application Tracker services."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from resumeforge.application_history import ApplicationHistoryError
from resumeforge.cli import run_init
from resumeforge.services.applications import (
    add_tracked_application_event,
    capture_application_snapshot,
    create_tracked_application,
    get_tracked_application,
    inspect_application_snapshot,
    list_tracked_application_events,
    list_tracked_applications,
    update_tracked_application_status,
    verify_tracked_application,
)

JOB_ID = "systems-admin-12345678"


def prepare_workspace(tmp_path: Path) -> Path:
    """Initialize a workspace containing one synthetic imported job."""
    run_init(tmp_path)

    posting_directory = tmp_path / "job-postings" / "incoming" / JOB_ID
    posting_directory.mkdir(parents=True)

    (posting_directory / "source.txt").write_text(
        "Synthetic Systems Administrator posting.",
        encoding="utf-8",
    )
    (posting_directory / "extracted.txt").write_text(
        "Synthetic Systems Administrator posting.",
        encoding="utf-8",
    )

    posting = {
        "job_id": JOB_ID,
        "title": "Systems Administrator",
        "company": "Example Systems",
        "location": "Remote",
        "url": "https://example.invalid/jobs/123",
        "source_file": "source.txt",
        "extracted_text_file": "extracted.txt",
        "source_sha256": "synthetic-hash",
        "imported_at": "2026-01-01T12:00:00+00:00",
        "analysis_status": "not_analyzed",
    }

    (posting_directory / "posting.yaml").write_text(
        yaml.safe_dump(posting, sort_keys=False),
        encoding="utf-8",
    )

    return tmp_path


def create_test_application(root: Path) -> dict[str, Any]:
    """Create one application through the shared service."""
    result = create_tracked_application(root, JOB_ID)
    return result["application"]


def test_create_application_returns_structured_metadata(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    result = create_tracked_application(root, JOB_ID)

    application = result["application"]
    application_id = application["application_id"]

    assert result["application_id"] == application_id
    assert application["job_id"] == JOB_ID
    assert application["status"] == "draft"
    assert result["application_path"].is_file()
    assert result["events_path"].is_file()


def test_list_and_get_applications(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    first = create_test_application(root)
    second = create_test_application(root)

    applications = list_tracked_applications(root)
    application_ids = {application["application_id"] for application in applications}

    assert first["application_id"] in application_ids
    assert second["application_id"] in application_ids

    loaded = get_tracked_application(
        root,
        first["application_id"],
    )

    assert loaded["application_id"] == first["application_id"]
    assert loaded["job_id"] == JOB_ID


def test_status_update_is_recorded_in_event_history(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    application_id = application["application_id"]

    updated = update_tracked_application_status(
        root,
        application_id,
        "submitted",
        note="Synthetic submission event.",
    )

    assert updated["status"] == "submitted"

    event_result = list_tracked_application_events(
        root,
        application_id,
    )

    assert event_result["issues"] == []
    assert len(event_result["events"]) == 2
    assert event_result["events"][-1]["event_type"] == "status_changed"

    verification = verify_tracked_application(
        root,
        application_id,
    )

    assert verification["ok"] is True
    assert verification["event_count"] == 2


def test_custom_event_is_appended(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    application_id = application["application_id"]

    original = list_tracked_application_events(
        root,
        application_id,
    )
    original_events = original["events"]

    event = add_tracked_application_event(
        root,
        application_id,
        event_type="interview",
        occurred_on="2026-12-10",
        note="Synthetic first-round interview.",
    )

    updated = list_tracked_application_events(
        root,
        application_id,
    )

    assert updated["issues"] == []
    assert len(updated["events"]) == len(original_events) + 1
    assert updated["events"][:-1] == original_events
    assert updated["events"][-1]["event_id"] == event["event_id"]
    assert updated["events"][-1]["payload"]["occurred_on"] == "2026-12-10"


def test_custom_event_rejects_invalid_date(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)

    with pytest.raises(ApplicationHistoryError, match="YYYY-MM-DD"):
        add_tracked_application_event(
            root,
            application["application_id"],
            event_type="interview",
            occurred_on="December 10",
        )


def test_snapshot_capture_inspection_and_verification(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    application_id = application["application_id"]

    result = capture_application_snapshot(
        root,
        application_id,
        note="Synthetic service-layer snapshot.",
    )

    snapshot = result["snapshot"]
    snapshot_id = snapshot["snapshot_id"]

    assert result["application_id"] == application_id
    assert result["snapshot_directory"].is_dir()
    assert result["manifest_path"].is_file()
    assert snapshot["file_count"] >= 1

    inspection = inspect_application_snapshot(
        root,
        application_id,
        snapshot_id,
    )

    assert inspection["application_id"] == application_id
    assert inspection["snapshot_id"] == snapshot_id
    assert inspection["file_count"] == snapshot["file_count"]
    assert inspection["note"] == "Synthetic service-layer snapshot."

    verification = verify_tracked_application(
        root,
        application_id,
    )

    assert verification["ok"] is True
    assert verification["event_count"] == 2
    assert verification["snapshot_count"] == 1
    assert verification["verified_snapshot_count"] == 1
    assert verification["issues"] == []


def test_snapshot_tampering_is_reported_by_verification(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    application_id = application["application_id"]

    result = capture_application_snapshot(
        root,
        application_id,
    )
    snapshot_id = result["snapshot"]["snapshot_id"]

    source_path = (
        result["snapshot_directory"]
        / "workspace"
        / "job-postings"
        / "incoming"
        / JOB_ID
        / "source.txt"
    )
    source_path.write_text(
        "Modified after capture.",
        encoding="utf-8",
    )

    verification = verify_tracked_application(
        root,
        application_id,
    )

    assert verification["ok"] is False
    assert verification["snapshot_count"] == 1
    assert any("hash mismatch" in issue.lower() for issue in verification["issues"])

    # Inspection remains a read-only metadata operation. It does not claim
    # that the archived files have passed integrity verification.
    inspection = inspect_application_snapshot(
        root,
        application_id,
        snapshot_id,
    )

    assert inspection["snapshot_id"] == snapshot_id


def test_event_log_warnings_are_returned_to_the_interface(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    application_id = application["application_id"]

    events_path = root / "applications" / application_id / "events.jsonl"

    event = json.loads(events_path.read_text(encoding="utf-8").splitlines()[0])
    event["payload"]["job_id"] = "tampered-job-id"

    events_path.write_text(
        json.dumps(event, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    result = list_tracked_application_events(
        root,
        application_id,
    )

    assert len(result["events"]) == 1
    assert result["issues"]
    assert any("Event hash is invalid" in issue for issue in result["issues"])


def test_services_reject_uninitialized_workspace(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="not initialized"):
        list_tracked_applications(tmp_path)

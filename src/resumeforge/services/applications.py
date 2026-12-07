"""Application tracking services shared by application interfaces."""

from pathlib import Path
from typing import Any

from resumeforge.application_events import _read_and_verify_events
from resumeforge.application_history import (
    add_application_event,
    capture_application,
    create_application,
    list_applications,
    load_application,
    update_application_status,
)
from resumeforge.application_snapshots import (
    inspect_snapshot,
    verify_application,
)
from resumeforge.services.workspace import require_initialized_workspace


def create_tracked_application(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Create an application for an imported job posting."""
    project_root = require_initialized_workspace(root)

    application = create_application(project_root, job_id)
    application_id = application["application_id"]
    application_directory = project_root / "applications" / application_id

    return {
        "application": application,
        "application_id": application_id,
        "application_path": application_directory / "application.yaml",
        "events_path": application_directory / "events.jsonl",
    }


def list_tracked_applications(
    root: str | Path,
) -> list[dict[str, Any]]:
    """Return all application records."""
    project_root = require_initialized_workspace(root)
    return list_applications(project_root)


def get_tracked_application(
    root: str | Path,
    application_id: str,
) -> dict[str, Any]:
    """Return one application record."""
    project_root = require_initialized_workspace(root)
    return load_application(project_root, application_id)


def update_tracked_application_status(
    root: str | Path,
    application_id: str,
    status: str,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Update application status and append its corresponding event."""
    project_root = require_initialized_workspace(root)

    return update_application_status(
        project_root,
        application_id,
        status,
        note=note,
    )


def add_tracked_application_event(
    root: str | Path,
    application_id: str,
    *,
    event_type: str,
    occurred_on: str | None = None,
    note: str = "",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a custom application milestone or note."""
    project_root = require_initialized_workspace(root)

    return add_application_event(
        project_root,
        application_id,
        event_type=event_type,
        occurred_on=occurred_on,
        note=note,
        payload=payload,
    )


def list_tracked_application_events(
    root: str | Path,
    application_id: str,
) -> dict[str, Any]:
    """Return application events and any event-log integrity warnings.

    Existing events are never modified. A damaged event log is returned with
    its issues so an interface can display the warnings to the user.
    """
    project_root = require_initialized_workspace(root)

    # Loading first validates the application ID and confirms that the
    # requested application exists before its event-log path is constructed.
    application = load_application(project_root, application_id)

    application_directory = project_root / "applications" / application["application_id"]
    events, issues = _read_and_verify_events(application_directory)

    return {
        "application_id": application["application_id"],
        "events": events,
        "issues": issues,
    }


def capture_application_snapshot(
    root: str | Path,
    application_id: str,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Capture an immutable application snapshot and return its locations."""
    project_root = require_initialized_workspace(root)

    snapshot = capture_application(
        project_root,
        application_id,
        note=note,
    )

    snapshot_directory = (
        project_root / "applications" / application_id / "snapshots" / snapshot["snapshot_id"]
    )

    return {
        "application_id": application_id,
        "snapshot": snapshot,
        "snapshot_directory": snapshot_directory,
        "manifest_path": snapshot_directory / "manifest.yaml",
    }


def inspect_application_snapshot(
    root: str | Path,
    application_id: str,
    snapshot_id: str,
) -> dict[str, Any]:
    """Return read-only details about one application snapshot."""
    project_root = require_initialized_workspace(root)

    return inspect_snapshot(
        project_root,
        application_id,
        snapshot_id,
    )


def verify_tracked_application(
    root: str | Path,
    application_id: str,
) -> dict[str, Any]:
    """Verify an application's event history and all stored snapshots."""
    project_root = require_initialized_workspace(root)

    return verify_application(
        project_root,
        application_id,
    )

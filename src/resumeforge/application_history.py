"""Application lifecycle management and command-line interface."""

from __future__ import annotations

import argparse
import re
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from resumeforge.application_events import (
    _append_event,
    _directory_lock,
    _read_and_verify_events,
)
from resumeforge.application_models import (
    APPLICATION_ID_PATTERN,
    APPLICATION_SCHEMA_VERSION,
    APPLICATION_STATUSES,
    ApplicationHistoryError,
    _application_directory,
    _applications_directory,
    _load_yaml_mapping,
    _now,
    _safe_application_id,
    _safe_job_id,
    _workspace_root,
    _write_application,
)
from resumeforge.application_snapshots import (
    capture_application,
    inspect_snapshot,
    verify_application,
)


def _load_posting(root: Path, job_id: str) -> dict[str, Any]:
    """Load and validate the imported posting metadata."""
    posting_path = root / "job-postings" / "incoming" / job_id / "posting.yaml"
    posting = _load_yaml_mapping(posting_path, "Job posting metadata")

    if posting.get("job_id") != job_id:
        raise ApplicationHistoryError("Posting metadata job ID does not match the requested job.")

    return posting


def _load_application(
    root: Path,
    application_id: str,
) -> dict[str, Any]:
    """Load an application and validate its identity."""
    safe_id = _safe_application_id(application_id)
    application = _load_yaml_mapping(
        _application_directory(root, safe_id) / "application.yaml",
        "Application metadata",
    )

    if application.get("application_id") != safe_id:
        raise ApplicationHistoryError("Application metadata ID does not match its directory.")

    if application.get("schema_version") != APPLICATION_SCHEMA_VERSION:
        raise ApplicationHistoryError("Unsupported application schema version.")

    if application.get("status") not in APPLICATION_STATUSES:
        raise ApplicationHistoryError("Application metadata contains an invalid status.")

    if application.get("job_id") != _safe_job_id(application.get("job_id")):
        raise ApplicationHistoryError("Application metadata contains an invalid job ID.")

    return application


def load_application(
    root: str | Path | None,
    application_id: str,
) -> dict[str, Any]:
    """Load one application record."""
    project_root = _workspace_root(root)
    return _load_application(project_root, application_id)


def _next_application_id(root: Path) -> str:
    """Allocate the next application ID for the current UTC year."""
    applications_directory = _applications_directory(root)
    applications_directory.mkdir(parents=True, exist_ok=True)

    year = datetime.now(UTC).year
    lock_directory = applications_directory / ".allocation.lock"

    with _directory_lock(
        lock_directory,
        description="application ID allocation",
    ):
        highest = 0

        for path in applications_directory.iterdir():
            if not path.is_dir():
                continue

            match = re.fullmatch(
                rf"APP-{year}-([0-9]{{4}})",
                path.name,
            )

            if match:
                highest = max(highest, int(match.group(1)))

        next_number = highest + 1

        while next_number <= 9999:
            application_id = f"APP-{year}-{next_number:04d}"
            application_directory = applications_directory / application_id

            try:
                application_directory.mkdir()
                return application_id
            except FileExistsError:
                next_number += 1

        raise ApplicationHistoryError(f"No application IDs remain for {year}.")


def create_application(
    root: str | Path | None,
    job_id: str,
) -> dict[str, Any]:
    """Create an application linked to an imported job posting."""
    project_root = _workspace_root(root)
    safe_job_id = _safe_job_id(job_id)
    posting = _load_posting(project_root, safe_job_id)

    application_id = _next_application_id(project_root)
    application_directory = _application_directory(
        project_root,
        application_id,
    )
    created_at = _now()

    application = {
        "schema_version": APPLICATION_SCHEMA_VERSION,
        "application_id": application_id,
        "job_id": safe_job_id,
        "title": str(posting.get("title") or ""),
        "company": str(posting.get("company") or ""),
        "location": str(posting.get("location") or ""),
        "url": str(posting.get("url") or ""),
        "status": "draft",
        "created_at": created_at,
        "updated_at": created_at,
        "snapshots": [],
        "latest_snapshot_id": None,
    }

    try:
        _write_application(
            project_root,
            application_id,
            application,
        )
        _append_event(
            application_directory,
            "application_created",
            {
                "job_id": safe_job_id,
                "initial_status": "draft",
            },
        )
    except Exception:
        shutil.rmtree(application_directory, ignore_errors=True)
        raise

    return application


def list_applications(
    root: str | Path | None,
) -> list[dict[str, Any]]:
    """Return application metadata sorted by creation time."""
    project_root = _workspace_root(root)
    applications_directory = _applications_directory(project_root)

    if not applications_directory.is_dir():
        return []

    applications: list[dict[str, Any]] = []

    for directory in sorted(applications_directory.iterdir()):
        if not directory.is_dir() or not APPLICATION_ID_PATTERN.fullmatch(directory.name):
            continue

        application = _load_application(project_root, directory.name)
        applications.append(application)

    return sorted(
        applications,
        key=lambda item: (
            item.get("created_at", ""),
            item.get("application_id", ""),
        ),
    )


def update_application_status(
    root: str | Path | None,
    application_id: str,
    status: str,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Update current status and append a corresponding event."""
    if status not in APPLICATION_STATUSES:
        raise ApplicationHistoryError(
            "Status must be one of: " + ", ".join(sorted(APPLICATION_STATUSES))
        )

    if not isinstance(note, str):
        raise ApplicationHistoryError("Status notes must be text.")

    project_root = _workspace_root(root)
    application = _load_application(project_root, application_id)
    previous_status = application["status"]

    if previous_status == status:
        raise ApplicationHistoryError(f"Application is already in status '{status}'.")

    application_directory = _application_directory(
        project_root,
        application_id,
    )

    _append_event(
        application_directory,
        "status_changed",
        {
            "from": previous_status,
            "to": status,
            "note": note.strip(),
        },
    )

    application["status"] = status
    application["updated_at"] = _now()

    _write_application(
        project_root,
        application_id,
        application,
    )

    return application


def add_application_event(
    root: str | Path | None,
    application_id: str,
    *,
    event_type: str,
    occurred_on: str | None = None,
    note: str = "",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append an application milestone or note to its event history."""
    from resumeforge.application_models import EVENT_TYPE_PATTERN

    if not isinstance(event_type, str) or not EVENT_TYPE_PATTERN.fullmatch(event_type):
        raise ApplicationHistoryError(
            "Event type must begin with a lowercase letter and contain "
            "only lowercase letters, numbers, and underscores."
        )

    if event_type in {"application_created", "status_changed", "snapshot_captured"}:
        raise ApplicationHistoryError(f"Event type '{event_type}' is reserved for ResumeForge.")

    if not isinstance(note, str):
        raise ApplicationHistoryError("Event notes must be text.")

    event_payload: dict[str, Any] = {}

    if payload is not None:
        if not isinstance(payload, dict):
            raise ApplicationHistoryError("Event payload must be a mapping.")
        event_payload.update(payload)

    if occurred_on is not None:
        if not isinstance(occurred_on, str):
            raise ApplicationHistoryError("Event date must use YYYY-MM-DD.")

        try:
            parsed_date = date.fromisoformat(occurred_on)
        except ValueError as error:
            raise ApplicationHistoryError("Event date must use YYYY-MM-DD.") from error

        if parsed_date.isoformat() != occurred_on:
            raise ApplicationHistoryError("Event date must use YYYY-MM-DD.")

        event_payload["occurred_on"] = occurred_on

    if note.strip():
        event_payload["note"] = note.strip()

    project_root = _workspace_root(root)
    _load_application(project_root, application_id)

    return _append_event(
        _application_directory(project_root, application_id),
        event_type,
        event_payload,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeforge-applications",
        description=(
            "Track job applications, record milestones, "
            "preserve snapshots, and verify historical integrity."
        ),
    )

    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="ResumeForge workspace root.",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    create_parser = commands.add_parser(
        "create",
        help="Create an application linked to an imported job posting.",
    )
    create_parser.add_argument("job_id")

    list_parser = commands.add_parser(
        "list",
        help="List application records.",
    )
    list_parser.add_argument(
        "--status",
        choices=sorted(APPLICATION_STATUSES),
        help="Optionally filter by current application status.",
    )

    show_parser = commands.add_parser(
        "show",
        help="Display one application and its event history.",
    )
    show_parser.add_argument("application_id")

    status_parser = commands.add_parser(
        "status",
        help="Update an application's current status.",
    )
    status_parser.add_argument("application_id")
    status_parser.add_argument(
        "status",
        choices=sorted(APPLICATION_STATUSES),
    )
    status_parser.add_argument(
        "--note",
        default="",
        help="Optional note describing the status change.",
    )

    event_parser = commands.add_parser(
        "event",
        help="Append an interview, follow-up, or other application event.",
    )
    event_parser.add_argument("application_id")
    event_parser.add_argument(
        "--type",
        dest="event_type",
        required=True,
        help="Event type, such as interview or follow_up.",
    )
    event_parser.add_argument(
        "--date",
        dest="occurred_on",
        help="Optional event date in YYYY-MM-DD format.",
    )
    event_parser.add_argument(
        "--note",
        default="",
        help="Optional event notes.",
    )

    capture_parser = commands.add_parser(
        "capture",
        help="Preserve current application inputs and generated artifacts.",
    )
    capture_parser.add_argument("application_id")
    capture_parser.add_argument(
        "--note",
        default="",
        help="Optional note describing this snapshot.",
    )

    inspect_parser = commands.add_parser(
        "inspect",
        help="Display the contents and metadata of a preserved snapshot.",
    )
    inspect_parser.add_argument("application_id")
    inspect_parser.add_argument("snapshot_id")

    verify_parser = commands.add_parser(
        "verify",
        help="Verify application events and snapshot integrity.",
    )
    verify_parser.add_argument("application_id")

    return parser


def _show_application(
    root: Path,
    application_id: str,
) -> int:
    """Display application metadata and its event history."""
    application = _load_application(root, application_id)
    application_directory = _application_directory(root, application_id)
    events, issues = _read_and_verify_events(application_directory)

    print(
        yaml.safe_dump(
            application,
            sort_keys=False,
            allow_unicode=True,
        ),
        end="",
    )

    print("\nEvent history:")

    if not events:
        print("  No events recorded.")
    else:
        for event in events:
            payload = event.get("payload", {})
            print(
                f"  {event.get('timestamp', '(unknown time)')} "
                f"{event.get('event_type', '(unknown event)')}"
            )

            if isinstance(payload, dict):
                note = payload.get("note")

                if note:
                    print(f"    {note}")

                if event.get("event_type") == "status_changed":
                    print(f"    {payload.get('from')} -> {payload.get('to')}")

                if event.get("event_type") == "snapshot_captured":
                    print(f"    Snapshot: {payload.get('snapshot_id')}")

    if issues:
        print("\nEvent log warnings:")

        for issue in issues:
            print(f"  WARNING: {issue}")

    return 0


def _inspect_snapshot(
    root: Path,
    application_id: str,
    snapshot_id: str,
) -> int:
    """Display the contents and provenance of one preserved snapshot."""
    result = inspect_snapshot(
        root,
        application_id,
        snapshot_id,
    )

    print(f"Application: {result['application_id']}")
    print(f"Job: {result['job_id']}")
    print(f"Snapshot: {result['snapshot_id']}")
    print(f"Captured: {result.get('captured_at') or '(unknown)'}")
    print(f"Files preserved: {result.get('file_count', 0)}")
    print(f"Manifest SHA-256: {result.get('manifest_sha256', '(unknown)')}")

    environment = result.get("environment", {})
    if isinstance(environment, dict):
        print("\nCapture environment:")
        print(f"  ResumeForge: {environment.get('resumeforge_version') or '(unknown)'}")
        print(f"  Python: {environment.get('python_version') or '(unknown)'}")
        print(f"  Platform: {environment.get('platform') or '(unknown)'}")

        generation_environment = environment.get("generation")
        if isinstance(generation_environment, dict):
            print("\nGeneration environment:")
            print(
                yaml.safe_dump(
                    generation_environment,
                    sort_keys=False,
                    allow_unicode=True,
                ),
                end="",
            )

    selected_ids = result.get("selected_record_ids", [])
    print("\nSelected career records:")
    if selected_ids:
        for record_id in selected_ids:
            print(f"  - {record_id}")
    else:
        print("  None recorded.")

    bundle = result.get("generation_bundle")
    print("\nGeneration input bundle:")
    if isinstance(bundle, dict):
        manifest_path = bundle.get("manifest", "(unknown)")
        directory = (
            str(Path(manifest_path).parent)
            if manifest_path != "(unknown)"
            else "(unknown)"
        )

        print(f"  ID: {bundle.get('generation_id', '(unknown)')}")
        print(f"  Directory: {directory}")
        print(f"  Manifest: {manifest_path}")
        print(f"  Input count: {bundle.get('input_count', '(unknown)')}")
        print(f"  SHA-256: {bundle.get('manifest_sha256', '(unknown)')}")
    else:
        print("  Not recorded in this snapshot.")

    generated_files = result.get("generated_files", [])
    print("\nGenerated artifacts:")
    if generated_files:
        for item in generated_files:
            print(f"  {item.get('format', 'unknown')}: {item.get('path', '(unknown path)')}")
    else:
        print("  No generated artifacts recorded.")

    print("\nPreserved files:")
    for entry in result.get("files", []):
        print(f"  {entry['path']} ({entry.get('size_bytes', '?')} bytes)")

    note = result.get("note")
    if note:
        print(f"\nSnapshot note: {note}")

    print("\nIntegrity:")
    print(
        "  Inspection completed. Run 'applications verify' "
        "to check all stored hashes and event history."
    )

    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the application history command-line interface."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = _workspace_root(args.root)

    try:
        if args.command == "create":
            application = create_application(root, args.job_id)
            print(f"Application created: {application['application_id']}")
            print(f"Job: {application['job_id']}")
            print(f"Position: {application['title']}")
            print(f"Company: {application['company']}")
            return 0

        if args.command == "list":
            applications = list_applications(root)

            if args.status:
                applications = [item for item in applications if item.get("status") == args.status]

            if not applications:
                print("No applications found.")
                return 0

            print(f"{'APPLICATION ID':<20} {'STATUS':<14} {'COMPANY':<24} TITLE")
            print("-" * 88)

            for application in applications:
                print(
                    f"{application['application_id']:<20} "
                    f"{application['status']:<14} "
                    f"{application.get('company', '')[:23]:<24} "
                    f"{application.get('title', '')}"
                )

            print(f"\nTotal applications: {len(applications)}")
            return 0

        if args.command == "show":
            return _show_application(root, args.application_id)

        if args.command == "status":
            application = update_application_status(
                root,
                args.application_id,
                args.status,
                note=args.note,
            )
            print(
                f"Application {application['application_id']} "
                f"status updated to: {application['status']}"
            )
            return 0

        if args.command == "event":
            event = add_application_event(
                root,
                args.application_id,
                event_type=args.event_type,
                occurred_on=args.occurred_on,
                note=args.note,
            )
            print(f"Application event recorded: {event['event_id']}")
            return 0

        if args.command == "capture":
            snapshot = capture_application(
                root,
                args.application_id,
                note=args.note,
            )
            print(f"Snapshot captured: {snapshot['snapshot_id']}")
            print(f"Files preserved: {snapshot['file_count']}")
            print(f"Manifest SHA-256: {snapshot['manifest_sha256']}")
            return 0

        if args.command == "inspect":
            return _inspect_snapshot(
                root,
                args.application_id,
                args.snapshot_id,
            )

        if args.command == "verify":
            report = verify_application(root, args.application_id)

            print(f"Application: {report['application_id']}")
            print(f"Events checked: {report['event_count']}")
            print(f"Snapshots found: {report['snapshot_count']}")
            print(f"Snapshots verified: {report['verified_snapshot_count']}")

            if report["ok"]:
                print("\nApplication integrity verification successful.")
                return 0

            print("\nApplication integrity verification found issues:")

            for issue in report["issues"]:
                print(f"  ERROR: {issue}")

            return 1

    except (
        ApplicationHistoryError,
        OSError,
        yaml.YAMLError,
    ) as error:
        parser.exit(2, f"Error: {error}\n")

    parser.error("Unknown application command.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

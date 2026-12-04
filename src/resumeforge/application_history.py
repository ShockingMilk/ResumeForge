"""Application history, event tracking, and historical snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from resumeforge import __version__
from resumeforge.record_store import load_records

APPLICATION_STATUSES = {
    "draft",
    "preparing",
    "submitted",
    "interviewing",
    "offer",
    "accepted",
    "rejected",
    "withdrawn",
    "closed",
}

APPLICATION_ID_PATTERN = re.compile(r"APP-[0-9]{4}-[0-9]{4}")
JOB_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
EVENT_TYPE_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,39}")

APPLICATION_SCHEMA_VERSION = "1.0"
LOCK_TIMEOUT_SECONDS = 10.0
LOCK_RETRY_SECONDS = 0.05

CAREER_RECORD_TYPES = {
    "employment",
    "achievement",
    "education",
    "certification",
    "skill",
    "project",
    "volunteer",
}


class ApplicationHistoryError(Exception):
    """Raised when an application history operation cannot be completed."""


def _now() -> str:
    """Return a UTC timestamp without fractional seconds."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _sha256_bytes(content: bytes) -> str:
    """Calculate a SHA-256 digest for bytes."""
    return hashlib.sha256(content).hexdigest()


def _sha256_file(path: Path) -> str:
    """Calculate a SHA-256 digest for a file."""
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _canonical_json(document: dict[str, Any]) -> bytes:
    """Serialize a mapping consistently for event hashing."""
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _event_hash(event: dict[str, Any]) -> str:
    """Hash an event without including its own hash field."""
    unhashed = {
        key: value
        for key, value in event.items()
        if key != "event_hash"
    }

    return _sha256_bytes(_canonical_json(unhashed))


def _safe_job_id(job_id: str) -> str:
    """Reject job IDs that could escape workspace directories."""
    if not isinstance(job_id, str) or not JOB_ID_PATTERN.fullmatch(job_id):
        raise ApplicationHistoryError("Invalid job ID.")

    return job_id


def _safe_application_id(application_id: str) -> str:
    """Validate the stable application identifier."""
    if not isinstance(application_id, str) or not APPLICATION_ID_PATTERN.fullmatch(
        application_id
    ):
        raise ApplicationHistoryError("Invalid application ID.")

    return application_id


def _workspace_root(root: str | Path | None) -> Path:
    """Resolve the workspace root."""
    return Path(root).expanduser().resolve() if root is not None else Path.cwd().resolve()


def _applications_directory(root: Path) -> Path:
    return root / "applications"


def _application_directory(root: Path, application_id: str) -> Path:
    safe_id = _safe_application_id(application_id)
    return _applications_directory(root) / safe_id


def _application_path(root: Path, application_id: str) -> Path:
    return _application_directory(root, application_id) / "application.yaml"


def _events_path(root: Path, application_id: str) -> Path:
    return _application_directory(root, application_id) / "events.jsonl"


def _load_yaml_mapping(path: Path, description: str) -> dict[str, Any]:
    """Load a YAML mapping and provide consistent errors."""
    if not path.is_file():
        raise ApplicationHistoryError(f"{description} not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ApplicationHistoryError(
            f"Unable to read {description}: {error}"
        ) from error

    if not isinstance(document, dict):
        raise ApplicationHistoryError(
            f"{description} must contain a YAML mapping."
        )

    return document


def _write_yaml_atomic(path: Path, document: dict[str, Any]) -> None:
    """Write YAML through a temporary file and atomic replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            yaml.safe_dump(
                document,
                handle,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            )
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_path, path)

    except (OSError, yaml.YAMLError) as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

        raise ApplicationHistoryError(
            f"Unable to write {path}: {error}"
        ) from error


def _write_application(
    root: Path,
    application_id: str,
    application: dict[str, Any],
) -> None:
    """Persist application metadata."""
    _write_yaml_atomic(
        _application_path(root, application_id),
        application,
    )


@contextmanager
def _directory_lock(
    lock_directory: Path,
    *,
    description: str,
) -> Iterator[None]:
    """Acquire a cross-platform lock by exclusively creating a directory."""
    lock_directory.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    acquired = False

    while not acquired:
        try:
            lock_directory.mkdir()
            acquired = True
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise ApplicationHistoryError(
                    f"Timed out waiting for {description} lock: {lock_directory}"
                ) from None

            time.sleep(LOCK_RETRY_SECONDS)
        except OSError as error:
            raise ApplicationHistoryError(
                f"Unable to acquire {description} lock: {error}"
            ) from error

    try:
        yield
    finally:
        try:
            lock_directory.rmdir()
        except OSError:
            pass


def _read_and_verify_events(
    application_directory: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Read an event log and validate its sequence and hash chain."""
    events_path = application_directory / "events.jsonl"

    if not events_path.is_file():
        return [], []

    events: list[dict[str, Any]] = []
    issues: list[str] = []
    previous_hash: str | None = None

    try:
        lines = events_path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        return [], [f"Could not read event log: {error}"]

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            issues.append(f"Event log contains an empty line at line {line_number}.")
            continue

        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            issues.append(f"Event log contains invalid JSON at line {line_number}.")
            continue

        if not isinstance(event, dict):
            issues.append(f"Event at line {line_number} is not a JSON object.")
            continue

        events.append(event)

        expected_sequence = len(events)

        if event.get("sequence") != expected_sequence:
            issues.append(
                f"Event sequence is invalid at line {line_number}."
            )

        if event.get("previous_event_hash") != previous_hash:
            issues.append(
                f"Previous event hash is invalid at line {line_number}."
            )

        stored_hash = event.get("event_hash")
        calculated_hash = _event_hash(event)

        if stored_hash != calculated_hash:
            issues.append(
                f"Event hash is invalid at line {line_number}."
            )

        previous_hash = (
            stored_hash if isinstance(stored_hash, str) else calculated_hash
        )

    return events, issues


def _append_event(
    application_directory: Path,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Append one hash-linked event without rewriting existing entries."""
    if not EVENT_TYPE_PATTERN.fullmatch(event_type):
        raise ApplicationHistoryError("Invalid event type.")

    events_path = application_directory / "events.jsonl"
    lock_directory = application_directory / ".events.lock"

    with _directory_lock(
        lock_directory,
        description="application event",
    ):
        events, issues = _read_and_verify_events(application_directory)

        if issues:
            raise ApplicationHistoryError(
                "Cannot append to an invalid event log: "
                + "; ".join(issues)
            )

        previous_hash = (
            events[-1].get("event_hash")
            if events
            else None
        )

        event = {
            "event_id": f"EVT-{uuid.uuid4().hex[:12]}",
            "sequence": len(events) + 1,
            "timestamp": _now(),
            "event_type": event_type,
            "payload": payload,
            "previous_event_hash": previous_hash,
        }
        event["event_hash"] = _event_hash(event)

        try:
            with events_path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(
                    json.dumps(
                        event,
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as error:
            raise ApplicationHistoryError(
                f"Unable to append application event: {error}"
            ) from error

    return event


def _load_posting(root: Path, job_id: str) -> dict[str, Any]:
    """Load and validate the imported posting metadata."""
    posting_path = (
        root
        / "job-postings"
        / "incoming"
        / job_id
        / "posting.yaml"
    )
    posting = _load_yaml_mapping(posting_path, "Job posting metadata")

    if posting.get("job_id") != job_id:
        raise ApplicationHistoryError(
            "Posting metadata job ID does not match the requested job."
        )

    return posting


def _load_application(
    root: Path,
    application_id: str,
) -> dict[str, Any]:
    """Load an application and validate its identity."""
    safe_id = _safe_application_id(application_id)
    application = _load_yaml_mapping(
        _application_path(root, safe_id),
        "Application metadata",
    )

    if application.get("application_id") != safe_id:
        raise ApplicationHistoryError(
            "Application metadata ID does not match its directory."
        )

    if application.get("schema_version") != APPLICATION_SCHEMA_VERSION:
        raise ApplicationHistoryError(
            "Unsupported application schema version."
        )

    if application.get("status") not in APPLICATION_STATUSES:
        raise ApplicationHistoryError(
            "Application metadata contains an invalid status."
        )

    if application.get("job_id") != _safe_job_id(application.get("job_id")):
        raise ApplicationHistoryError(
            "Application metadata contains an invalid job ID."
        )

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

        raise ApplicationHistoryError(
            f"No application IDs remain for {year}."
        )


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
        if not directory.is_dir() or not APPLICATION_ID_PATTERN.fullmatch(
            directory.name
        ):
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
            "Status must be one of: "
            + ", ".join(sorted(APPLICATION_STATUSES))
        )

    if not isinstance(note, str):
        raise ApplicationHistoryError("Status notes must be text.")

    project_root = _workspace_root(root)
    application = _load_application(project_root, application_id)
    previous_status = application["status"]

    if previous_status == status:
        raise ApplicationHistoryError(
            f"Application is already in status '{status}'."
        )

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
    if not isinstance(event_type, str) or not EVENT_TYPE_PATTERN.fullmatch(
        event_type
    ):
        raise ApplicationHistoryError(
            "Event type must begin with a lowercase letter and contain "
            "only lowercase letters, numbers, and underscores."
        )

    if event_type in {"application_created", "status_changed", "snapshot_captured"}:
        raise ApplicationHistoryError(
            f"Event type '{event_type}' is reserved for ResumeForge."
        )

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
            raise ApplicationHistoryError(
                "Event date must use YYYY-MM-DD."
            ) from error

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


def _path_has_symlink(root: Path, path: Path) -> bool:
    """Check whether any path component below the root is a symlink."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    current = root

    if current.is_symlink():
        return True

    for part in relative.parts:
        current = current / part

        if current.is_symlink():
            return True

    return False


def _add_snapshot_source(
    root: Path,
    path: Path,
    sources: dict[str, Path],
) -> None:
    """Add a regular file to the snapshot source collection."""
    if not path.exists():
        return

    if path.is_symlink() or _path_has_symlink(root, path):
        raise ApplicationHistoryError(
            f"Refusing to snapshot a symbolic link: {path}"
        )

    if not path.is_file():
        return

    try:
        relative = path.relative_to(root)
    except ValueError as error:
        raise ApplicationHistoryError(
            f"Snapshot source is outside the workspace: {path}"
        ) from error

    relative_name = relative.as_posix()

    if relative_name in sources:
        return

    sources[relative_name] = path


def _add_snapshot_directory(
    root: Path,
    directory: Path,
    sources: dict[str, Path],
) -> None:
    """Add regular files from one directory recursively."""
    if not directory.exists():
        return

    if directory.is_symlink() or _path_has_symlink(root, directory):
        raise ApplicationHistoryError(
            f"Refusing to snapshot a symbolic-link directory: {directory}"
        )

    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ApplicationHistoryError(
                f"Refusing to snapshot a symbolic link: {path}"
            )

        if path.is_file():
            _add_snapshot_source(root, path, sources)


def _selected_record_paths(
    root: Path,
    job_id: str,
) -> tuple[list[Path], list[str]]:
    """Resolve included career records from an approved selection."""
    selection_path = (
        root
        / "job-postings"
        / "selections"
        / f"{job_id}.yaml"
    )

    if not selection_path.is_file():
        return [], []

    selection = _load_yaml_mapping(
        selection_path,
        "Approved career selection",
    )

    if selection.get("job_id") != job_id:
        raise ApplicationHistoryError(
            "Selection job ID does not match the requested job."
        )

    if selection.get("status") != "approved":
        raise ApplicationHistoryError(
            "The career selection is not approved. "
            "Approve the selection before capturing an application."
        )

    if selection.get("match_report_reviewed") is not True:
        raise ApplicationHistoryError(
            "The match report has not been marked as reviewed."
        )

    selection_records = selection.get("records")

    if not isinstance(selection_records, list):
        raise ApplicationHistoryError(
            "Selection records must be a list."
        )

    selected_ids: set[str] = set()

    for item in selection_records:
        if not isinstance(item, dict):
            raise ApplicationHistoryError(
                "Every selection record must be a mapping."
            )

        decision = item.get("decision")

        if decision == "pending":
            raise ApplicationHistoryError(
                "The selection contains pending career-record decisions."
            )

        if decision not in {"include", "exclude"}:
            raise ApplicationHistoryError(
                f"Invalid selection decision: {decision!r}"
            )

        if decision == "include":
            record_id = item.get("record_id")

            if not isinstance(record_id, str) or not record_id:
                raise ApplicationHistoryError(
                    "An included selection record has no valid record ID."
                )

            if record_id in selected_ids:
                raise ApplicationHistoryError(
                    f"Duplicate selected career record ID: {record_id}"
                )

            selected_ids.add(record_id)

    if not selected_ids:
        return [], []

    try:
        stored_records = load_records(root)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise ApplicationHistoryError(
            f"Could not load selected career records: {error}"
        ) from error

    found: dict[str, tuple[str, Path, dict[str, Any]]] = {}

    for record_type, path, record in stored_records:
        if record_type not in CAREER_RECORD_TYPES:
            continue

        record_id = record.get("record_id")

        if isinstance(record_id, str) and record_id in selected_ids:
            if record_id in found:
                raise ApplicationHistoryError(
                    f"Duplicate career record ID found: {record_id}"
                )

            if record.get("privacy", "private") == "restricted":
                raise ApplicationHistoryError(
                    f"Selected career record {record_id} is restricted "
                    "and cannot be snapshotted."
                )

            found[record_id] = (record_type, path, record)

    missing_ids = selected_ids - set(found)

    if missing_ids:
        raise ApplicationHistoryError(
            "Selected career records could not be found: "
            + ", ".join(sorted(missing_ids))
        )

    ordered_paths = [
        found[record_id][1]
        for record_id in sorted(selected_ids)
    ]

    return ordered_paths, sorted(selected_ids)


def _add_generation_sources(
    root: Path,
    job_id: str,
    sources: dict[str, Path],
) -> None:
    """Add generation manifests, their outputs, profiles, and review reports."""
    output_directory = root / "output" / "resumes" / job_id

    manifest_names = (
        "manifest.yaml",
        "tailoring-manifest.yaml",
    )

    for manifest_name in manifest_names:
        manifest_path = output_directory / manifest_name

        if not manifest_path.is_file():
            continue

        manifest = _load_yaml_mapping(
            manifest_path,
            "Resume generation manifest",
        )

        if manifest.get("job_id") != job_id:
            raise ApplicationHistoryError(
                f"Generation manifest job ID mismatch: {manifest_path}"
            )

        _add_snapshot_source(root, manifest_path, sources)

        resume_profile = manifest.get("resume_profile")

        if isinstance(resume_profile, dict):
            profile_id = resume_profile.get("profile_id")

            if isinstance(profile_id, str) and re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_-]*",
                profile_id,
            ):
                profile_path = (
                    root
                    / "config"
                    / "resume_profiles"
                    / f"{profile_id}.yaml"
                )
                _add_snapshot_source(root, profile_path, sources)

        generated_files = manifest.get("generated_files")

        if not isinstance(generated_files, list):
            raise ApplicationHistoryError(
                f"Manifest generated_files must be a list: {manifest_path}"
            )

        for item in generated_files:
            if not isinstance(item, dict):
                raise ApplicationHistoryError(
                    f"Invalid generated file entry in {manifest_path}"
                )

            relative_name = item.get("path")

            if not isinstance(relative_name, str) or not relative_name:
                raise ApplicationHistoryError(
                    f"Generated file entry has no valid path: {manifest_path}"
                )

            relative = PurePosixPath(relative_name)

            if (
                relative.is_absolute()
                or ".." in relative.parts
                or "\\" in relative_name
            ):
                raise ApplicationHistoryError(
                    f"Unsafe generated file path in manifest: {relative_name}"
                )

            expected_prefix = PurePosixPath(
                "output",
                "resumes",
                job_id,
            )

            if relative.parts[: len(expected_prefix.parts)] != expected_prefix.parts:
                raise ApplicationHistoryError(
                    f"Generated file is outside the job output directory: "
                    f"{relative_name}"
                )

            _add_snapshot_source(
                root,
                root.joinpath(*relative.parts),
                sources,
            )

    review_report = output_directory / "review-report.yaml"
    _add_snapshot_source(root, review_report, sources)


def _collect_snapshot_sources(
    root: Path,
    job_id: str,
) -> tuple[dict[str, Path], list[str]]:
    """Collect only the workflow inputs and outputs relevant to one application."""
    sources: dict[str, Path] = {}

    posting_directory = (
        root
        / "job-postings"
        / "incoming"
        / job_id
    )
    _add_snapshot_directory(root, posting_directory, sources)

    workflow_files = (
        root / "job-postings" / "analyzed" / f"{job_id}.yaml",
        root / "job-postings" / "matches" / f"{job_id}.yaml",
        root / "job-postings" / "priorities" / f"{job_id}.yaml",
        root / "job-postings" / "selections" / f"{job_id}.yaml",
        root / "job-postings" / "tailoring" / f"{job_id}.yaml",
        root / "data" / "personal" / "profile.yaml",
    )

    for path in workflow_files:
        _add_snapshot_source(root, path, sources)

    selected_paths, selected_ids = _selected_record_paths(root, job_id)

    for path in selected_paths:
        _add_snapshot_source(root, path, sources)

    _add_generation_sources(root, job_id, sources)

    if not sources:
        raise ApplicationHistoryError(
            "No application source files were found to snapshot."
        )

    return sources, selected_ids


def _new_snapshot_id() -> str:
    """Generate a timestamped snapshot identifier."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    suffix = uuid.uuid4().hex[:8]

    return f"SNAP-{timestamp}-{suffix}"


def _safe_manifest_relative_path(value: Any) -> PurePosixPath:
    """Validate a workspace-relative path stored in a snapshot manifest."""
    if not isinstance(value, str) or not value:
        raise ApplicationHistoryError("Snapshot manifest contains an invalid path.")

    relative = PurePosixPath(value)

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or "\\" in value
        or not relative.parts
    ):
        raise ApplicationHistoryError(
            f"Unsafe path in snapshot manifest: {value!r}"
        )

    return relative


def _copy_snapshot_files(
    root: Path,
    snapshot_directory: Path,
    sources: dict[str, Path],
) -> list[dict[str, Any]]:
    """Copy source files into a snapshot and record their fingerprints."""
    workspace_directory = snapshot_directory / "workspace"
    entries: list[dict[str, Any]] = []

    for relative_name, source_path in sorted(sources.items()):
        relative = _safe_manifest_relative_path(relative_name)

        if source_path.is_symlink() or _path_has_symlink(root, source_path):
            raise ApplicationHistoryError(
                f"Snapshot source became a symbolic link: {source_path}"
            )

        if not source_path.is_file():
            raise ApplicationHistoryError(
                f"Snapshot source disappeared: {source_path}"
            )

        destination = workspace_directory.joinpath(*relative.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)

        shutil.copy2(source_path, destination)

        entries.append(
            {
                "path": relative.as_posix(),
                "sha256": _sha256_file(destination),
                "size_bytes": destination.stat().st_size,
            }
        )

    return entries


def capture_application(
    root: str | Path | None,
    application_id: str,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Capture current application inputs and generated artifacts."""
    if not isinstance(note, str):
        raise ApplicationHistoryError("Snapshot notes must be text.")

    project_root = _workspace_root(root)
    application = _load_application(project_root, application_id)
    application_directory = _application_directory(
        project_root,
        application_id,
    )

    sources, selected_ids = _collect_snapshot_sources(
        project_root,
        application["job_id"],
    )

    snapshot_id = _new_snapshot_id()
    snapshots_directory = application_directory / "snapshots"
    snapshot_directory = snapshots_directory / snapshot_id

    snapshots_directory.mkdir(parents=True, exist_ok=True)

    try:
        snapshot_directory.mkdir(exist_ok=False)
    except FileExistsError as error:
        raise ApplicationHistoryError(
            f"Snapshot already exists: {snapshot_id}"
        ) from error

    event_recorded = False

    try:
        captured_at = _now()
        entries = _copy_snapshot_files(
            project_root,
            snapshot_directory,
            sources,
        )

        manifest = {
            "manifest_version": 1,
            "application_id": application_id,
            "job_id": application["job_id"],
            "snapshot_id": snapshot_id,
            "captured_at": captured_at,
            "resume_forge_version": __version__,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "selected_record_ids": selected_ids,
            "file_count": len(entries),
            "files": entries,
            "note": note.strip(),
            "integrity": {
                "algorithm": "sha256",
                "scope": (
                    "Every file listed in files is fingerprinted by "
                    "its workspace-relative path, byte size, and SHA-256 digest."
                ),
            },
        }

        manifest_path = snapshot_directory / "manifest.yaml"
        _write_yaml_atomic(manifest_path, manifest)

        manifest_hash = _sha256_file(manifest_path)

        snapshot_metadata = {
            "snapshot_id": snapshot_id,
            "captured_at": captured_at,
            "file_count": len(entries),
            "manifest_sha256": manifest_hash,
        }

        _append_event(
            application_directory,
            "snapshot_captured",
            {
                "snapshot_id": snapshot_id,
                "captured_at": captured_at,
                "file_count": len(entries),
                "manifest_sha256": manifest_hash,
                "note": note.strip(),
            },
        )
        event_recorded = True

        application["snapshots"].append(snapshot_metadata)
        application["latest_snapshot_id"] = snapshot_id
        application["updated_at"] = _now()

        _write_application(
            project_root,
            application_id,
            application,
        )

        return snapshot_metadata

    except Exception:
        # Once an event references a snapshot, retain it for investigation.
        if not event_recorded:
            shutil.rmtree(snapshot_directory, ignore_errors=True)
        raise


def _snapshot_directories(
    application_directory: Path,
) -> dict[str, Path]:
    """Return snapshot directories indexed by their directory names."""
    snapshots_directory = application_directory / "snapshots"

    if not snapshots_directory.is_dir():
        return {}

    return {
        path.name: path
        for path in snapshots_directory.iterdir()
        if path.is_dir()
    }


def verify_application(
    root: str | Path | None,
    application_id: str,
) -> dict[str, Any]:
    """Verify event history, snapshot manifests, and preserved file contents."""
    project_root = _workspace_root(root)
    application = _load_application(project_root, application_id)
    application_directory = _application_directory(
        project_root,
        application_id,
    )

    events_path = application_directory / "events.jsonl"

    if not events_path.is_file():
        issues = ["Application event log is missing."]
    else:
        issues = []

    events, event_issues = _read_and_verify_events(application_directory)
    issues.extend(event_issues)

    expected_status: str | None = None
    captured_events: dict[str, dict[str, Any]] = {}

    for event in events:
        event_type = event.get("event_type")
        payload = event.get("payload", {})

        if not isinstance(payload, dict):
            issues.append(
                f"Event payload is invalid: {event.get('event_id', '(unknown)')}"
            )
            continue

        if event_type == "application_created":
            if expected_status is not None:
                issues.append("Application creation event appears more than once.")
            expected_status = payload.get("initial_status", "draft")

            if payload.get("job_id") != application.get("job_id"):
                issues.append("Application creation event has a mismatched job ID.")

        elif event_type == "status_changed":
            new_status = payload.get("to")

            if new_status not in APPLICATION_STATUSES:
                issues.append("Status event contains an invalid destination status.")
            else:
                expected_status = new_status

        elif event_type == "snapshot_captured":
            snapshot_id = payload.get("snapshot_id")

            if not isinstance(snapshot_id, str):
                issues.append("Snapshot event has no valid snapshot ID.")
                continue

            if snapshot_id in captured_events:
                issues.append(
                    f"Snapshot is referenced by multiple events: {snapshot_id}"
                )
            else:
                captured_events[snapshot_id] = event

    if not events:
        issues.append("Application event history is empty.")
    elif expected_status is not None and application.get("status") != expected_status:
        issues.append(
            "Current application status does not match its event history."
        )

    metadata_snapshots = application.get("snapshots", [])

    if not isinstance(metadata_snapshots, list):
        issues.append("Application snapshots metadata must be a list.")
        metadata_snapshots = []

    metadata_by_id: dict[str, dict[str, Any]] = {}

    for item in metadata_snapshots:
        if not isinstance(item, dict):
            issues.append("Application contains an invalid snapshot metadata entry.")
            continue

        snapshot_id = item.get("snapshot_id")

        if not isinstance(snapshot_id, str):
            issues.append("Snapshot metadata has no valid snapshot ID.")
            continue

        if snapshot_id in metadata_by_id:
            issues.append(
                f"Duplicate snapshot metadata entry: {snapshot_id}"
            )
            continue

        metadata_by_id[snapshot_id] = item

    metadata_snapshot_ids = set(metadata_by_id)
    event_snapshot_ids = set(captured_events)

    if metadata_snapshot_ids != event_snapshot_ids:
        issues.append(
            "Application snapshot metadata does not match snapshot event history."
        )

    for snapshot_id, event in captured_events.items():
        metadata_item = metadata_by_id.get(snapshot_id)
        payload = event.get("payload", {})

        if metadata_item is None or not isinstance(payload, dict):
            issues.append(
                f"Snapshot metadata is missing or invalid: {snapshot_id}"
            )
            continue

        if metadata_item.get("manifest_sha256") != payload.get(
            "manifest_sha256"
        ):
            issues.append(
                f"Snapshot metadata fingerprint mismatch: {snapshot_id}"
            )

        if metadata_item.get("file_count") != payload.get("file_count"):
            issues.append(
                f"Snapshot metadata file count mismatch: {snapshot_id}"
            )

    snapshot_directories = _snapshot_directories(application_directory)
    stored_snapshot_ids = set(snapshot_directories)
    unreferenced = stored_snapshot_ids - event_snapshot_ids

    if unreferenced:
        issues.append(
            "Unreferenced snapshot directories found: "
            + ", ".join(sorted(unreferenced))
        )

    verified_snapshot_count = 0

    for snapshot_id in sorted(event_snapshot_ids):
        snapshot_directory = snapshot_directories.get(snapshot_id)

        if snapshot_directory is None:
            issues.append(f"Snapshot directory is missing: {snapshot_id}")
            continue

        manifest_path = snapshot_directory / "manifest.yaml"

        if manifest_path.is_symlink():
            issues.append(
                f"Snapshot manifest is a symbolic link: {snapshot_id}"
            )
            continue

        if not manifest_path.is_file():
            issues.append(f"Snapshot manifest is missing: {snapshot_id}")
            continue

        try:
            manifest_bytes = manifest_path.read_bytes()
            manifest = yaml.safe_load(manifest_bytes)
        except (OSError, yaml.YAMLError) as error:
            issues.append(
                f"Could not read snapshot manifest {snapshot_id}: {error}"
            )
            continue

        if not isinstance(manifest, dict):
            issues.append(
                f"Snapshot manifest is not a YAML mapping: {snapshot_id}"
            )
            continue

        if manifest.get("application_id") != application_id:
            issues.append(
                f"Snapshot application ID mismatch: {snapshot_id}"
            )

        if manifest.get("job_id") != application.get("job_id"):
            issues.append(
                f"Snapshot job ID mismatch: {snapshot_id}"
            )

        if manifest.get("snapshot_id") != snapshot_id:
            issues.append(
                f"Snapshot ID mismatch: {snapshot_id}"
            )

        event_payload = captured_events[snapshot_id].get("payload", {})
        manifest_hash = _sha256_bytes(manifest_bytes)

        if isinstance(event_payload, dict):
            if manifest_hash != event_payload.get("manifest_sha256"):
                issues.append(
                    f"Snapshot manifest hash mismatch: {snapshot_id}"
                )

        metadata_item = metadata_by_id.get(snapshot_id)

        if metadata_item is not None:
            if manifest_hash != metadata_item.get("manifest_sha256"):
                issues.append(
                    f"Application snapshot manifest fingerprint mismatch: "
                    f"{snapshot_id}"
                )

        entries = manifest.get("files")

        if not isinstance(entries, list):
            issues.append(
                f"Snapshot manifest files must be a list: {snapshot_id}"
            )
            continue

        if manifest.get("file_count") != len(entries):
            issues.append(
                f"Snapshot file count does not match its manifest: {snapshot_id}"
            )

        workspace_directory = snapshot_directory / "workspace"
        listed_paths: set[str] = set()
        snapshot_valid = True

        for entry in entries:
            if not isinstance(entry, dict):
                issues.append(
                    f"Invalid file entry in snapshot manifest: {snapshot_id}"
                )
                snapshot_valid = False
                continue

            try:
                relative = _safe_manifest_relative_path(entry.get("path"))
            except ApplicationHistoryError as error:
                issues.append(f"{snapshot_id}: {error}")
                snapshot_valid = False
                continue

            relative_name = relative.as_posix()

            if relative_name in listed_paths:
                issues.append(
                    f"Duplicate snapshot manifest path: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False
                continue

            listed_paths.add(relative_name)

            file_path = workspace_directory.joinpath(*relative.parts)

            if file_path.is_symlink():
                issues.append(
                    f"Snapshot file is a symbolic link: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False
                continue

            if _path_has_symlink(snapshot_directory, file_path):
                issues.append(
                    f"Snapshot file path contains a symbolic link: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False
                continue

            if not file_path.is_file():
                issues.append(
                    f"Snapshot file is missing: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False
                continue

            try:
                actual_size = file_path.stat().st_size
                actual_hash = _sha256_file(file_path)
            except OSError as error:
                issues.append(
                    f"Could not verify snapshot file "
                    f"{snapshot_id}/{relative_name}: {error}"
                )
                snapshot_valid = False
                continue

            if actual_size != entry.get("size_bytes"):
                issues.append(
                    f"Snapshot file size mismatch: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False

            if actual_hash != entry.get("sha256"):
                issues.append(
                    f"Snapshot file hash mismatch: "
                    f"{snapshot_id}/{relative_name}"
                )
                snapshot_valid = False

        if workspace_directory.is_dir():
            actual_paths = {
                path.relative_to(workspace_directory).as_posix()
                for path in workspace_directory.rglob("*")
                if path.is_file()
            }

            if actual_paths != listed_paths:
                issues.append(
                    f"Snapshot contains unlisted or missing files: {snapshot_id}"
                )
                snapshot_valid = False

        if snapshot_valid:
            verified_snapshot_count += 1

    return {
        "application_id": application_id,
        "ok": not issues,
        "event_count": len(events),
        "snapshot_count": len(event_snapshot_ids),
        "verified_snapshot_count": verified_snapshot_count,
        "issues": issues,
    }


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
                    print(
                        f"    {payload.get('from')} -> {payload.get('to')}"
                    )

                if event.get("event_type") == "snapshot_captured":
                    print(
                        f"    Snapshot: {payload.get('snapshot_id')}"
                    )

    if issues:
        print("\nEvent log warnings:")
        for issue in issues:
            print(f"  WARNING: {issue}")

    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the application history command-line interface."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = _workspace_root(args.root)

    try:
        if args.command == "create":
            application = create_application(root, args.job_id)
            print(
                f"Application created: "
                f"{application['application_id']}"
            )
            print(f"Job: {application['job_id']}")
            print(f"Position: {application['title']}")
            print(f"Company: {application['company']}")
            return 0

        if args.command == "list":
            applications = list_applications(root)

            if args.status:
                applications = [
                    item
                    for item in applications
                    if item.get("status") == args.status
                ]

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

        if args.command == "verify":
            report = verify_application(root, args.application_id)

            print(f"Application: {report['application_id']}")
            print(f"Events checked: {report['event_count']}")
            print(f"Snapshots found: {report['snapshot_count']}")
            print(
                "Snapshots verified: "
                f"{report['verified_snapshot_count']}"
            )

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
"""Application snapshot creation and historical integrity verification."""

from __future__ import annotations

import platform
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from resumeforge import __version__
from resumeforge.application_events import (
    _append_event,
    _read_and_verify_events,
)
from resumeforge.application_models import (
    APPLICATION_STATUSES,
    CAREER_RECORD_TYPES,
    ApplicationHistoryError,
    _application_directory,
    _load_yaml_mapping,
    _now,
    _path_has_symlink,
    _safe_manifest_relative_path,
    _sha256_bytes,
    _sha256_file,
    _workspace_root,
    _write_application,
    _write_yaml_atomic,
)
from resumeforge.record_store import load_records


def _add_snapshot_source(
    root: Path,
    path: Path,
    sources: dict[str, Path],
) -> None:
    """Add a regular file to the snapshot source collection."""
    if not path.exists():
        return

    if path.is_symlink() or _path_has_symlink(root, path):
        raise ApplicationHistoryError(f"Refusing to snapshot a symbolic link: {path}")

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
            raise ApplicationHistoryError(f"Refusing to snapshot a symbolic link: {path}")

        if path.is_file():
            _add_snapshot_source(root, path, sources)


def _new_snapshot_id() -> str:
    """Generate a timestamped snapshot identifier."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    suffix = uuid.uuid4().hex[:8]

    return f"SNAP-{timestamp}-{suffix}"


def _selected_record_paths(
    root: Path,
    job_id: str,
) -> tuple[list[Path], list[str]]:
    """Resolve included career records from an approved selection."""
    selection_path = root / "job-postings" / "selections" / f"{job_id}.yaml"

    if not selection_path.is_file():
        return [], []

    selection = _load_yaml_mapping(
        selection_path,
        "Approved career selection",
    )

    if selection.get("job_id") != job_id:
        raise ApplicationHistoryError("Selection job ID does not match the requested job.")

    if selection.get("status") != "approved":
        raise ApplicationHistoryError(
            "The career selection is not approved. "
            "Approve the selection before capturing an application."
        )

    if selection.get("match_report_reviewed") is not True:
        raise ApplicationHistoryError("The match report has not been marked as reviewed.")

    selection_records = selection.get("records")

    if not isinstance(selection_records, list):
        raise ApplicationHistoryError("Selection records must be a list.")

    selected_ids: set[str] = set()

    for item in selection_records:
        if not isinstance(item, dict):
            raise ApplicationHistoryError("Every selection record must be a mapping.")

        decision = item.get("decision")

        if decision == "pending":
            raise ApplicationHistoryError("The selection contains pending career-record decisions.")

        if decision not in {"include", "exclude"}:
            raise ApplicationHistoryError(f"Invalid selection decision: {decision!r}")

        if decision == "include":
            record_id = item.get("record_id")

            if not isinstance(record_id, str) or not record_id:
                raise ApplicationHistoryError(
                    "An included selection record has no valid record ID."
                )

            if record_id in selected_ids:
                raise ApplicationHistoryError(f"Duplicate selected career record ID: {record_id}")

            selected_ids.add(record_id)

    if not selected_ids:
        return [], []

    try:
        stored_records = load_records(root)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise ApplicationHistoryError(f"Could not load selected career records: {error}") from error

    found: dict[str, tuple[str, Path, dict[str, Any]]] = {}

    for record_type, path, record in stored_records:
        if record_type not in CAREER_RECORD_TYPES:
            continue

        record_id = record.get("record_id")

        if isinstance(record_id, str) and record_id in selected_ids:
            if record_id in found:
                raise ApplicationHistoryError(f"Duplicate career record ID found: {record_id}")

            if record.get("privacy", "private") == "restricted":
                raise ApplicationHistoryError(
                    f"Selected career record {record_id} is restricted and cannot be snapshotted."
                )

            found[record_id] = (record_type, path, record)

    missing_ids = selected_ids - set(found)

    if missing_ids:
        raise ApplicationHistoryError(
            "Selected career records could not be found: " + ", ".join(sorted(missing_ids))
        )

    ordered_paths = [found[record_id][1] for record_id in sorted(selected_ids)]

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
            raise ApplicationHistoryError(f"Generation manifest job ID mismatch: {manifest_path}")

        _add_snapshot_source(root, manifest_path, sources)

        resume_profile = manifest.get("resume_profile")

        if isinstance(resume_profile, dict):
            profile_id = resume_profile.get("profile_id")

            if isinstance(profile_id, str) and re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_-]*",
                profile_id,
            ):
                profile_path = root / "config" / "resume_profiles" / f"{profile_id}.yaml"
                _add_snapshot_source(root, profile_path, sources)

        generated_files = manifest.get("generated_files")

        if not isinstance(generated_files, list):
            raise ApplicationHistoryError(
                f"Manifest generated_files must be a list: {manifest_path}"
            )

        for item in generated_files:
            if not isinstance(item, dict):
                raise ApplicationHistoryError(f"Invalid generated file entry in {manifest_path}")

            relative_name = item.get("path")

            if not isinstance(relative_name, str) or not relative_name:
                raise ApplicationHistoryError(
                    f"Generated file entry has no valid path: {manifest_path}"
                )

            relative = PurePosixPath(relative_name)

            if relative.is_absolute() or ".." in relative.parts or "\\" in relative_name:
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
                    f"Generated file is outside the job output directory: {relative_name}"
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

    posting_directory = root / "job-postings" / "incoming" / job_id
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
        raise ApplicationHistoryError("No application source files were found to snapshot.")

    return sources, selected_ids


def _new_snapshot_id() -> str:
    """Generate a timestamped snapshot identifier."""
    timestamp = (
        __import__("datetime").datetime.now(__import__("datetime").UTC).strftime("%Y%m%dT%H%M%S")
    )
    suffix = uuid.uuid4().hex[:8]

    return f"SNAP-{timestamp}-{suffix}"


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
            raise ApplicationHistoryError(f"Snapshot source became a symbolic link: {source_path}")

        if not source_path.is_file():
            raise ApplicationHistoryError(f"Snapshot source disappeared: {source_path}")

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
    application = _load_yaml_mapping(
        _application_directory(project_root, application_id) / "application.yaml",
        "Application metadata",
    )

    if application.get("application_id") != application_id:
        raise ApplicationHistoryError("Application metadata ID does not match its directory.")

    if application.get("schema_version") != "1.0":
        raise ApplicationHistoryError("Unsupported application schema version.")

    if not isinstance(application.get("snapshots"), list):
        raise ApplicationHistoryError("Application snapshots metadata must be a list.")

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
        raise ApplicationHistoryError(f"Snapshot already exists: {snapshot_id}") from error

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

    return {path.name: path for path in snapshots_directory.iterdir() if path.is_dir()}


def verify_application(
    root: str | Path | None,
    application_id: str,
) -> dict[str, Any]:
    """Verify event history, snapshot manifests, and preserved file contents."""
    project_root = _workspace_root(root)
    application = _load_yaml_mapping(
        _application_directory(project_root, application_id) / "application.yaml",
        "Application metadata",
    )

    if application.get("application_id") != application_id:
        raise ApplicationHistoryError("Application metadata ID does not match its directory.")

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
            issues.append(f"Event payload is invalid: {event.get('event_id', '(unknown)')}")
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
                issues.append(f"Snapshot is referenced by multiple events: {snapshot_id}")
            else:
                captured_events[snapshot_id] = event

    if not events:
        issues.append("Application event history is empty.")
    elif expected_status is not None and application.get("status") != expected_status:
        issues.append("Current application status does not match its event history.")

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
            issues.append(f"Duplicate snapshot metadata entry: {snapshot_id}")
            continue

        metadata_by_id[snapshot_id] = item

    metadata_snapshot_ids = set(metadata_by_id)
    event_snapshot_ids = set(captured_events)

    if metadata_snapshot_ids != event_snapshot_ids:
        issues.append("Application snapshot metadata does not match snapshot event history.")

    for snapshot_id, event in captured_events.items():
        metadata_item = metadata_by_id.get(snapshot_id)
        payload = event.get("payload", {})

        if metadata_item is None or not isinstance(payload, dict):
            issues.append(f"Snapshot metadata is missing or invalid: {snapshot_id}")
            continue

        if metadata_item.get("manifest_sha256") != payload.get("manifest_sha256"):
            issues.append(f"Snapshot metadata fingerprint mismatch: {snapshot_id}")

        if metadata_item.get("file_count") != payload.get("file_count"):
            issues.append(f"Snapshot metadata file count mismatch: {snapshot_id}")

    snapshot_directories = _snapshot_directories(application_directory)
    stored_snapshot_ids = set(snapshot_directories)
    unreferenced = stored_snapshot_ids - event_snapshot_ids

    if unreferenced:
        issues.append("Unreferenced snapshot directories found: " + ", ".join(sorted(unreferenced)))

    verified_snapshot_count = 0

    for snapshot_id in sorted(event_snapshot_ids):
        snapshot_directory = snapshot_directories.get(snapshot_id)

        if snapshot_directory is None:
            issues.append(f"Snapshot directory is missing: {snapshot_id}")
            continue

        manifest_path = snapshot_directory / "manifest.yaml"

        if manifest_path.is_symlink():
            issues.append(f"Snapshot manifest is a symbolic link: {snapshot_id}")
            continue

        if not manifest_path.is_file():
            issues.append(f"Snapshot manifest is missing: {snapshot_id}")
            continue

        try:
            manifest_bytes = manifest_path.read_bytes()
            manifest = yaml.safe_load(manifest_bytes)
        except (OSError, yaml.YAMLError) as error:
            issues.append(f"Could not read snapshot manifest {snapshot_id}: {error}")
            continue

        if not isinstance(manifest, dict):
            issues.append(f"Snapshot manifest is not a YAML mapping: {snapshot_id}")
            continue

        if manifest.get("application_id") != application_id:
            issues.append(f"Snapshot application ID mismatch: {snapshot_id}")

        if manifest.get("job_id") != application.get("job_id"):
            issues.append(f"Snapshot job ID mismatch: {snapshot_id}")

        if manifest.get("snapshot_id") != snapshot_id:
            issues.append(f"Snapshot ID mismatch: {snapshot_id}")

        event_payload = captured_events[snapshot_id].get("payload", {})
        manifest_hash = _sha256_bytes(manifest_bytes)

        if isinstance(event_payload, dict):
            if manifest_hash != event_payload.get("manifest_sha256"):
                issues.append(f"Snapshot manifest hash mismatch: {snapshot_id}")

        metadata_item = metadata_by_id.get(snapshot_id)

        if metadata_item is not None:
            if manifest_hash != metadata_item.get("manifest_sha256"):
                issues.append(f"Application snapshot manifest fingerprint mismatch: {snapshot_id}")

        entries = manifest.get("files")

        if not isinstance(entries, list):
            issues.append(f"Snapshot manifest files must be a list: {snapshot_id}")
            continue

        if manifest.get("file_count") != len(entries):
            issues.append(f"Snapshot file count does not match its manifest: {snapshot_id}")

        workspace_directory = snapshot_directory / "workspace"
        listed_paths: set[str] = set()
        snapshot_valid = True

        for entry in entries:
            if not isinstance(entry, dict):
                issues.append(f"Invalid file entry in snapshot manifest: {snapshot_id}")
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
                issues.append(f"Duplicate snapshot manifest path: {snapshot_id}/{relative_name}")
                snapshot_valid = False
                continue

            listed_paths.add(relative_name)

            file_path = workspace_directory.joinpath(*relative.parts)

            if file_path.is_symlink():
                issues.append(f"Snapshot file is a symbolic link: {snapshot_id}/{relative_name}")
                snapshot_valid = False
                continue

            if _path_has_symlink(snapshot_directory, file_path):
                issues.append(
                    f"Snapshot file path contains a symbolic link: {snapshot_id}/{relative_name}"
                )
                snapshot_valid = False
                continue

            if not file_path.is_file():
                issues.append(f"Snapshot file is missing: {snapshot_id}/{relative_name}")
                snapshot_valid = False
                continue

            try:
                actual_size = file_path.stat().st_size
                actual_hash = _sha256_file(file_path)
            except OSError as error:
                issues.append(
                    f"Could not verify snapshot file {snapshot_id}/{relative_name}: {error}"
                )
                snapshot_valid = False
                continue

            if actual_size != entry.get("size_bytes"):
                issues.append(f"Snapshot file size mismatch: {snapshot_id}/{relative_name}")
                snapshot_valid = False

            if actual_hash != entry.get("sha256"):
                issues.append(f"Snapshot file hash mismatch: {snapshot_id}/{relative_name}")
                snapshot_valid = False

        if workspace_directory.is_dir():
            actual_paths = {
                path.relative_to(workspace_directory).as_posix()
                for path in workspace_directory.rglob("*")
                if path.is_file()
            }

            if actual_paths != listed_paths:
                issues.append(f"Snapshot contains unlisted or missing files: {snapshot_id}")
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

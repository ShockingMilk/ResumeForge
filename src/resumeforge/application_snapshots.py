"""Application snapshot creation, inspection, and historical integrity verification."""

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

_GENERATION_PROFILE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_GENERATION_DIRECTORY_PREFIX = PurePosixPath(
    "output",
    "resumes",
)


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


def _safe_generation_path(
    value: Any,
    *,
    description: str,
) -> PurePosixPath:
    """Validate a workspace-relative path from a generation manifest."""

    if not isinstance(value, str) or not value:
        raise ApplicationHistoryError(f"{description} must be a non-empty relative path.")

    try:
        relative = _safe_manifest_relative_path(value)
    except ApplicationHistoryError as error:
        raise ApplicationHistoryError(f"Unsafe {description}: {error}") from error

    if "\\" in value:
        raise ApplicationHistoryError(f"Unsafe {description}: backslashes are not permitted.")

    return relative


def _generation_bundle_details(
    root: Path,
    job_id: str,
    generation_manifest: dict[str, Any],
    generation_manifest_path: Path,
) -> dict[str, Any] | None:
    """Validate and describe a generation bundle referenced by a manifest."""

    reference = generation_manifest.get("generation_bundle")

    if reference is None:
        return None

    if not isinstance(reference, dict):
        raise ApplicationHistoryError(
            f"Generation bundle reference is invalid: {generation_manifest_path}"
        )

    generation_id = reference.get("generation_id")

    if not isinstance(generation_id, str) or not generation_id:
        raise ApplicationHistoryError(
            f"Generation bundle ID is invalid: {generation_manifest_path}"
        )

    directory_relative = _safe_generation_path(
        reference.get("directory"),
        description="generation bundle directory",
    )
    manifest_relative = _safe_generation_path(
        reference.get("manifest"),
        description="generation bundle manifest path",
    )

    expected_prefix = _GENERATION_DIRECTORY_PREFIX / job_id / "generation-inputs"

    if directory_relative.parts[: len(expected_prefix.parts)] != expected_prefix.parts:
        raise ApplicationHistoryError(
            f"Generation bundle is outside the job output directory: "
            f"{directory_relative.as_posix()}"
        )

    if len(directory_relative.parts) != len(expected_prefix.parts) + 1:
        raise ApplicationHistoryError(
            f"Generation bundle directory has an invalid structure: {directory_relative.as_posix()}"
        )

    if directory_relative.name != generation_id:
        raise ApplicationHistoryError(
            "Generation bundle directory name does not match its generation ID."
        )

    expected_manifest = directory_relative / "manifest.yaml"

    if manifest_relative != expected_manifest:
        raise ApplicationHistoryError(
            "Generation bundle manifest path does not match its directory."
        )

    bundle_directory = root.joinpath(*directory_relative.parts)
    bundle_manifest_path = root.joinpath(*manifest_relative.parts)

    if (
        bundle_directory.is_symlink()
        or _path_has_symlink(root, bundle_directory)
        or bundle_manifest_path.is_symlink()
        or _path_has_symlink(root, bundle_manifest_path)
    ):
        raise ApplicationHistoryError("Generation bundle paths cannot contain symbolic links.")

    if not bundle_manifest_path.is_file():
        raise ApplicationHistoryError(
            f"Generation bundle manifest is missing: {manifest_relative.as_posix()}"
        )

    manifest_bytes = bundle_manifest_path.read_bytes()
    actual_manifest_hash = _sha256_bytes(manifest_bytes)

    if actual_manifest_hash != reference.get("manifest_sha256"):
        raise ApplicationHistoryError(
            f"Generation bundle manifest fingerprint mismatch: {generation_id}"
        )

    try:
        bundle_manifest = yaml.safe_load(manifest_bytes)
    except yaml.YAMLError as error:
        raise ApplicationHistoryError(
            f"Could not read generation bundle manifest: {error}"
        ) from error

    if not isinstance(bundle_manifest, dict):
        raise ApplicationHistoryError(
            f"Generation bundle manifest is not a mapping: {generation_id}"
        )

    if bundle_manifest.get("generation_id") != generation_id:
        raise ApplicationHistoryError(f"Generation bundle ID mismatch: {generation_id}")

    if bundle_manifest.get("job_id") != job_id:
        raise ApplicationHistoryError(f"Generation bundle job ID mismatch: {generation_id}")

    inputs = bundle_manifest.get("inputs")

    if not isinstance(inputs, list):
        raise ApplicationHistoryError(f"Generation bundle inputs must be a list: {generation_id}")

    if bundle_manifest.get("input_count") != len(inputs):
        raise ApplicationHistoryError(f"Generation bundle input count mismatch: {generation_id}")

    return {
        "generation_id": generation_id,
        "directory": directory_relative.as_posix(),
        "manifest": manifest_relative.as_posix(),
        "manifest_sha256": actual_manifest_hash,
        "input_count": len(inputs),
        "manifest_data": bundle_manifest,
    }


def _add_generation_sources(
    root: Path,
    job_id: str,
    sources: dict[str, Path],
) -> dict[str, Any] | None:
    """Add generation manifests, bundle inputs, outputs, profiles, and reviews."""

    output_directory = root / "output" / "resumes" / job_id
    generation_details = None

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

        if manifest_name == "manifest.yaml":
            generation_details = _generation_bundle_details(
                root,
                job_id,
                manifest,
                manifest_path,
            )

            if generation_details is not None:
                bundle_directory = root.joinpath(
                    *PurePosixPath(generation_details["directory"]).parts
                )
                _add_snapshot_directory(
                    root,
                    bundle_directory,
                    sources,
                )

        resume_profile = manifest.get("resume_profile")

        if isinstance(resume_profile, dict):
            profile_id = resume_profile.get("profile_id")

            if isinstance(profile_id, str) and _GENERATION_PROFILE_ID_PATTERN.fullmatch(profile_id):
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

            relative = _safe_generation_path(
                relative_name,
                description="generated file path",
            )

            expected_prefix = PurePosixPath("output", "resumes", job_id)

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

    return generation_details


def _collect_snapshot_sources(
    root: Path,
    job_id: str,
) -> tuple[dict[str, Path], list[str], dict[str, Any] | None]:
    """Collect workflow sources and prefer generation-time records when available."""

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

    generation_details = _add_generation_sources(
        root,
        job_id,
        sources,
    )

    if generation_details is not None:
        bundle_manifest = generation_details["manifest_data"]
        selected_ids = bundle_manifest.get("selected_record_ids", [])

        if not isinstance(selected_ids, list) or any(
            not isinstance(record_id, str) or not record_id for record_id in selected_ids
        ):
            raise ApplicationHistoryError(
                "Generation bundle selected_record_ids must be a list of IDs."
            )

        if len(selected_ids) != len(set(selected_ids)):
            raise ApplicationHistoryError(
                "Generation bundle contains duplicate selected record IDs."
            )

        selected_ids = sorted(selected_ids)

        # The bundle already contains the exact selected record bytes used
        # during generation. Do not substitute today's versions.
    else:
        selected_paths, selected_ids = _selected_record_paths(
            root,
            job_id,
        )

        for path in selected_paths:
            _add_snapshot_source(root, path, sources)

    if not sources:
        raise ApplicationHistoryError("No application source files were found to snapshot.")

    return sources, selected_ids, generation_details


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
    """Capture application inputs, generation bundles, and generated artifacts."""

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

    sources, selected_ids, generation_details = _collect_snapshot_sources(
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
            "manifest_version": 2,
            "application_id": application_id,
            "job_id": application["job_id"],
            "snapshot_id": snapshot_id,
            "captured_at": captured_at,
            "resume_forge_version": __version__,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "selected_record_ids": selected_ids,
            "generation_bundle": (
                {
                    "generation_id": generation_details["generation_id"],
                    "manifest": generation_details["manifest"],
                    "manifest_sha256": generation_details["manifest_sha256"],
                    "input_count": generation_details["input_count"],
                }
                if generation_details is not None
                else None
            ),
            "generation_environment": (
                generation_details["manifest_data"].get("environment")
                if generation_details is not None
                else None
            ),
            "file_count": len(entries),
            "files": entries,
            "note": note.strip(),
            "integrity": {
                "algorithm": "sha256",
                "scope": (
                    "Every file listed in files is fingerprinted by "
                    "its workspace-relative path, byte size, and SHA-256 digest. "
                    "Generation bundle manifests also fingerprint their own inputs."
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


def _verify_generation_bundle_in_snapshot(
    snapshot_id: str,
    workspace_directory: Path,
    listed_paths: set[str],
    generation_manifest_path: Path,
    issues: list[str],
) -> bool:
    """Verify the archived generation bundle and all of its preserved inputs."""

    try:
        generation_manifest = yaml.safe_load(generation_manifest_path.read_bytes())
    except (OSError, yaml.YAMLError) as error:
        issues.append(f"Could not read archived generation manifest for {snapshot_id}: {error}")
        return False

    if not isinstance(generation_manifest, dict):
        issues.append(f"Archived generation manifest is invalid: {snapshot_id}")
        return False

    reference = generation_manifest.get("generation_bundle")

    # Legacy generation manifests did not have generation bundles.
    if reference is None:
        return True

    if not isinstance(reference, dict):
        issues.append(f"Archived generation bundle reference is invalid: {snapshot_id}")
        return False

    try:
        bundle_directory = _safe_generation_path(
            reference.get("directory"),
            description="archived generation bundle directory",
        )
        bundle_manifest_relative = _safe_generation_path(
            reference.get("manifest"),
            description="archived generation bundle manifest",
        )
    except ApplicationHistoryError as error:
        issues.append(f"{snapshot_id}: {error}")
        return False

    expected_manifest = bundle_directory / "manifest.yaml"

    if bundle_manifest_relative != expected_manifest:
        issues.append(f"Archived generation bundle manifest path mismatch: {snapshot_id}")
        return False

    bundle_manifest_name = bundle_manifest_relative.as_posix()

    if bundle_manifest_name not in listed_paths:
        issues.append(f"Generation bundle manifest is not included in snapshot: {snapshot_id}")
        return False

    bundle_manifest_path = workspace_directory.joinpath(*bundle_manifest_relative.parts)

    if (
        bundle_manifest_path.is_symlink()
        or _path_has_symlink(workspace_directory, bundle_manifest_path)
        or not bundle_manifest_path.is_file()
    ):
        issues.append(f"Archived generation bundle manifest is missing or unsafe: {snapshot_id}")
        return False

    try:
        bundle_manifest_bytes = bundle_manifest_path.read_bytes()
        bundle_manifest = yaml.safe_load(bundle_manifest_bytes)
    except (OSError, yaml.YAMLError) as error:
        issues.append(
            f"Could not read archived generation bundle manifest for {snapshot_id}: {error}"
        )
        return False

    if _sha256_bytes(bundle_manifest_bytes) != reference.get("manifest_sha256"):
        issues.append(f"Archived generation bundle manifest hash mismatch: {snapshot_id}")

    if not isinstance(bundle_manifest, dict):
        issues.append(f"Archived generation bundle manifest is invalid: {snapshot_id}")
        return False

    if bundle_manifest.get("generation_id") != reference.get("generation_id"):
        issues.append(f"Archived generation bundle ID mismatch: {snapshot_id}")

    if bundle_manifest.get("job_id") != generation_manifest.get("job_id"):
        issues.append(f"Archived generation bundle job ID mismatch: {snapshot_id}")

    inputs = bundle_manifest.get("inputs")

    if not isinstance(inputs, list):
        issues.append(f"Archived generation bundle inputs are invalid: {snapshot_id}")
        return False

    if bundle_manifest.get("input_count") != len(inputs):
        issues.append(f"Archived generation bundle input count mismatch: {snapshot_id}")

    valid = True
    seen_paths: set[str] = set()

    for entry in inputs:
        if not isinstance(entry, dict):
            issues.append(f"Invalid generation bundle input entry: {snapshot_id}")
            valid = False
            continue

        try:
            relative = _safe_generation_path(
                entry.get("path"),
                description="generation bundle input path",
            )
        except ApplicationHistoryError as error:
            issues.append(f"{snapshot_id}: {error}")
            valid = False
            continue

        if not relative.parts or relative.parts[0] != "inputs":
            issues.append(
                f"Generation bundle input is outside its inputs directory: "
                f"{snapshot_id}/{relative.as_posix()}"
            )
            valid = False
            continue

        archived_relative = bundle_directory / relative
        archived_name = archived_relative.as_posix()

        if archived_name in seen_paths:
            issues.append(f"Duplicate generation bundle input path: {snapshot_id}/{archived_name}")
            valid = False
            continue

        seen_paths.add(archived_name)

        if archived_name not in listed_paths:
            issues.append(
                f"Generation bundle input is not included in snapshot: "
                f"{snapshot_id}/{archived_name}"
            )
            valid = False
            continue

        archived_path = workspace_directory.joinpath(*archived_relative.parts)

        if (
            archived_path.is_symlink()
            or _path_has_symlink(workspace_directory, archived_path)
            or not archived_path.is_file()
        ):
            issues.append(
                f"Generation bundle input is missing or unsafe: {snapshot_id}/{archived_name}"
            )
            valid = False
            continue

        try:
            actual_size = archived_path.stat().st_size
            actual_hash = _sha256_file(archived_path)
        except OSError as error:
            issues.append(
                f"Could not verify generation bundle input {snapshot_id}/{archived_name}: {error}"
            )
            valid = False
            continue

        if actual_size != entry.get("size_bytes"):
            issues.append(f"Generation bundle input size mismatch: {snapshot_id}/{archived_name}")
            valid = False

        if actual_hash != entry.get("sha256"):
            issues.append(f"Generation bundle input hash mismatch: {snapshot_id}/{archived_name}")
            valid = False

    return valid


def inspect_snapshot(
    root: str | Path | None,
    application_id: str,
    snapshot_id: str,
) -> dict[str, Any]:
    """Return read-only details about one stored application snapshot."""

    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise ApplicationHistoryError("A valid snapshot ID is required.")

    if "/" in snapshot_id or "\\" in snapshot_id or snapshot_id in {".", ".."}:
        raise ApplicationHistoryError("Invalid snapshot ID.")

    project_root = _workspace_root(root)
    application_directory = _application_directory(
        project_root,
        application_id,
    )

    application = _load_yaml_mapping(
        application_directory / "application.yaml",
        "Application metadata",
    )

    if application.get("application_id") != application_id:
        raise ApplicationHistoryError("Application metadata ID does not match its directory.")

    snapshot_directory = application_directory / "snapshots" / snapshot_id

    if (
        snapshot_directory.is_symlink()
        or _path_has_symlink(application_directory, snapshot_directory)
        or not snapshot_directory.is_dir()
    ):
        raise ApplicationHistoryError(f"Snapshot does not exist or is unsafe: {snapshot_id}")

    manifest_path = snapshot_directory / "manifest.yaml"

    if (
        manifest_path.is_symlink()
        or _path_has_symlink(snapshot_directory, manifest_path)
        or not manifest_path.is_file()
    ):
        raise ApplicationHistoryError(f"Snapshot manifest is missing or unsafe: {snapshot_id}")

    manifest = _load_yaml_mapping(
        manifest_path,
        "Snapshot manifest",
    )

    if manifest.get("application_id") != application_id:
        raise ApplicationHistoryError("Snapshot belongs to a different application.")

    if manifest.get("snapshot_id") != snapshot_id:
        raise ApplicationHistoryError("Snapshot manifest ID does not match its directory.")

    if manifest.get("job_id") != application.get("job_id"):
        raise ApplicationHistoryError("Snapshot job ID does not match the application.")

    entries = manifest.get("files")

    if not isinstance(entries, list):
        raise ApplicationHistoryError("Snapshot manifest files must be a list.")

    files = []

    for entry in entries:
        if not isinstance(entry, dict):
            raise ApplicationHistoryError("Snapshot contains an invalid file entry.")

        relative = _safe_manifest_relative_path(entry.get("path"))

        files.append(
            {
                "path": relative.as_posix(),
                "size_bytes": entry.get("size_bytes"),
                "sha256": entry.get("sha256"),
            }
        )

    generation_manifest_data = None
    workspace_directory = snapshot_directory / "workspace"

    generation_manifest_relative = PurePosixPath(
        "output",
        "resumes",
        str(application["job_id"]),
        "manifest.yaml",
    )

    generation_manifest_path = workspace_directory.joinpath(*generation_manifest_relative.parts)

    if generation_manifest_path.is_file() and not generation_manifest_path.is_symlink():
        try:
            generation_manifest_data = _load_yaml_mapping(
                generation_manifest_path,
                "Archived generation manifest",
            )
        except ApplicationHistoryError:
            generation_manifest_data = None

    generated_files = []

    if generation_manifest_data is not None:
        manifest_outputs = generation_manifest_data.get("generated_files", [])

        if isinstance(manifest_outputs, list):
            generated_files = [item for item in manifest_outputs if isinstance(item, dict)]

    return {
        "application_id": application_id,
        "job_id": application["job_id"],
        "snapshot_id": snapshot_id,
        "captured_at": manifest.get("captured_at"),
        "note": manifest.get("note", ""),
        "file_count": manifest.get("file_count", len(files)),
        "selected_record_ids": manifest.get("selected_record_ids", []),
        "environment": {
            "resumeforge_version": manifest.get("resume_forge_version"),
            "python_version": manifest.get("python_version"),
            "platform": manifest.get("platform"),
            "generation": manifest.get("generation_environment"),
        },
        "generation_bundle": manifest.get("generation_bundle"),
        "generated_files": generated_files,
        "files": files,
        "manifest_sha256": _sha256_file(manifest_path),
    }


def verify_application(
    root: str | Path | None,
    application_id: str,
) -> dict[str, Any]:
    """Verify event history, snapshot manifests, bundles, and file contents."""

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

        # Verify the inner generation bundle against the archived generation
        # manifest and the outer snapshot file inventory.
        archived_generation_manifest = workspace_directory / (
            PurePosixPath("output") / "resumes" / str(application.get("job_id")) / "manifest.yaml"
        )

        if archived_generation_manifest.is_file():
            bundle_valid = _verify_generation_bundle_in_snapshot(
                snapshot_id,
                workspace_directory,
                listed_paths,
                archived_generation_manifest,
                issues,
            )
            if not bundle_valid:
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

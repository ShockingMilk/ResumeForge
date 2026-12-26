"""Resume Studio services shared by application interfaces."""

import hashlib
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from resumeforge.job_source_validation import (
    load_approved_job_sources,
    priority_plan_is_current,
)
from resumeforge.requirement_prioritization import (
    PRIORITIES,
    build_priority_plan,
    load_priority_plan,
    validate_priority_plan,
)
from resumeforge.resume_generation import generate_resume
from resumeforge.resume_io import write_yaml
from resumeforge.resume_profiles import DEFAULT_PROFILE_ID, list_resume_profiles
from resumeforge.resume_review import record_human_review, review_generation
from resumeforge.resume_selection import (
    _approved_records,
    create_selection_draft,
    load_selection,
)
from resumeforge.resume_tailoring import (
    create_tailoring_draft,
    load_tailoring_plan,
    validate_tailoring_plan,
)
from resumeforge.resume_tailoring import (
    generate_tailored_resume as generate_tailored_resume_core,
)
from resumeforge.services.jobs import validate_job_id
from resumeforge.services.workspace import require_initialized_workspace


def _selection_path(root: Path, job_id: str) -> Path:
    """Return the job-specific selection path."""
    return root / "job-postings" / "selections" / f"{job_id}.yaml"


def _priority_path(root: Path, job_id: str) -> Path:
    """Return the job-specific priority-plan path."""
    return root / "job-postings" / "priorities" / f"{job_id}.yaml"


def _tailoring_path(root: Path, job_id: str) -> Path:
    """Return the job-specific tailoring-plan path."""
    return root / "job-postings" / "tailoring" / f"{job_id}.yaml"


def _tailoring_source_state(
    root: Path,
    job_id: str,
    plan: dict[str, Any],
) -> tuple[bool, list[dict[str, str]]]:
    """Compare a tailoring plan's recorded source hashes with current files."""
    sources = plan.get("sources")
    source_definitions = (
        (
            "Career selection",
            "selection_sha256",
            _selection_path(root, job_id),
        ),
        (
            "Matching report",
            "match_report_sha256",
            root / "job-postings" / "matches" / f"{job_id}.yaml",
        ),
        (
            "Requirement priority plan",
            "priority_plan_sha256",
            _priority_path(root, job_id),
        ),
    )

    changes: list[dict[str, str]] = []

    for label, hash_field, source_path in source_definitions:
        recorded_hash = sources.get(hash_field) if isinstance(sources, dict) else None

        try:
            current_hash = (
                hashlib.sha256(source_path.read_bytes()).hexdigest()
                if source_path.is_file()
                else None
            )
        except OSError:
            current_hash = None

        if not isinstance(recorded_hash, str) or current_hash != recorded_hash:
            changes.append(
                {
                    "label": label,
                    "path": str(source_path.relative_to(root)),
                }
            )

    return not changes, changes


def _utc_timestamp() -> str:
    """Return a consistent UTC timestamp for workflow history."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _priority_source_files_exist(root: Path, job_id: str) -> bool:
    """Return whether either authoritative job source file exists."""
    analysis_path = root / "job-postings" / "analyzed" / f"{job_id}.yaml"
    match_path = root / "job-postings" / "matches" / f"{job_id}.yaml"
    return analysis_path.exists() or match_path.exists()


def _priority_source_state(
    root: Path,
    job_id: str,
    plan: dict[str, Any],
) -> tuple[bool | None, str | None]:
    """Determine whether a saved priority plan matches approved job sources.

    None means no source files exist. This preserves lightweight service
    fixtures and legacy workspaces that have not yet imported job sources.
    If either source exists, both must be valid and the plan must carry
    matching source fingerprints.
    """
    if not _priority_source_files_exist(root, job_id):
        return None, None

    try:
        sources = load_approved_job_sources(root, job_id)
    except (ValueError, OSError) as error:
        return False, str(error)

    if not priority_plan_is_current(plan, sources):
        return False, (
            "The priority plan does not match the currently approved job "
            "analysis and match report. Refresh the plan before reviewing "
            "priorities or continuing to tailoring."
        )

    return True, None


def _require_current_priority_plan(
    root: Path,
    job_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Require a current, reviewed priority plan with acknowledged archive."""
    plan = load_priority_plan(root, job_id)
    is_current, source_error = _priority_source_state(root, job_id, plan)

    if is_current is not True:
        raise ValueError(
            source_error
            or "Approved job sources are required. Review the job analysis "
            "and match report before continuing."
        )

    if plan.get("review_status") != "reviewed":
        raise ValueError("The requirement priority plan must be reviewed before tailoring.")

    archived = plan.get("archived_requirements", [])
    if not isinstance(archived, list):
        raise ValueError("Archived priority requirements must be a list.")

    unacknowledged = [
        item.get("requirement_id", "unknown")
        for item in archived
        if not isinstance(item, dict) or item.get("acknowledged") is not True
    ]

    if unacknowledged:
        raise ValueError(
            "Acknowledge every archived requirement before continuing: " + ", ".join(unacknowledged)
        )

    validate_priority_plan(plan, job_id)
    return plan, load_approved_job_sources(root, job_id)


def _attach_priority_source_metadata(
    plan: dict[str, Any],
    sources: dict[str, Any],
) -> None:
    """Record the exact approved source versions represented by a plan."""
    analysis = sources["analysis"]

    plan["source_analysis_version"] = analysis.get("analysis_version")
    plan["source_analysis_fingerprint"] = sources["analysis_fingerprint"]
    plan["source_match_report_fingerprint"] = sources["match_report_fingerprint"]


def _validate_mapping(
    value: Any,
    description: str,
) -> dict[str, Any]:
    """Require a mapping with nonempty string keys."""
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be a mapping.")

    invalid_keys = [key for key in value if not isinstance(key, str) or not key.strip()]
    if invalid_keys:
        raise ValueError(f"{description} must use nonempty string IDs as keys.")

    return value


def _unknown_ids(
    supplied: dict[str, Any],
    known: set[str],
) -> list[str]:
    """Return unknown string IDs in stable order."""
    return sorted(set(supplied) - known)


def _records_by_id(
    records: Any,
    *,
    id_field: str,
    description: str,
) -> dict[str, dict[str, Any]]:
    """Index records while rejecting malformed and duplicate IDs."""
    if not isinstance(records, list):
        raise ValueError(f"{description} must be a list.")

    indexed: dict[str, dict[str, Any]] = {}

    for item in records:
        if not isinstance(item, dict):
            raise ValueError(f"Every {description[:-1]} must be a mapping.")

        record_id = item.get(id_field)
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError(f"Every {description[:-1]} must have a valid {id_field}.")

        if record_id in indexed:
            raise ValueError(f"Duplicate {id_field}: {record_id}")

        indexed[record_id] = item

    return indexed


def create_resume_selection(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create a selection draft and return its path and loaded contents."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    selection_path = create_selection_draft(
        project_root,
        validated_id,
        overwrite=overwrite,
    )
    selection = load_selection(project_root, validated_id)

    return {
        "job_id": validated_id,
        "selection_path": selection_path,
        "selection": selection,
    }


def get_resume_selection(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a job's user-editable resume selection."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    selection = load_selection(project_root, validated_id)

    return {
        "job_id": validated_id,
        "selection_path": _selection_path(project_root, validated_id),
        "selection": selection,
    }


def update_resume_selection(
    root: str | Path,
    job_id: str,
    *,
    decisions: dict[str, str] | None = None,
    notes: dict[str, str] | None = None,
    match_report_reviewed: bool | None = None,
    approve: bool = False,
) -> dict[str, Any]:
    """Update job-specific career-record decisions without editing source records.

    Actual content changes invalidate an existing approval. An unchanged
    submission preserves the current status. Approval is restored only when
    explicitly requested and the core selection resolver accepts the complete
    candidate selection.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    result = get_resume_selection(project_root, validated_id)
    selection = result["selection"]

    if not isinstance(approve, bool):
        raise ValueError("approve must be a boolean.")

    if match_report_reviewed is not None and not isinstance(match_report_reviewed, bool):
        raise ValueError("match_report_reviewed must be a boolean.")

    decisions = _validate_mapping(
        {} if decisions is None else decisions,
        "Selection decisions",
    )
    notes = _validate_mapping(
        {} if notes is None else notes,
        "Selection notes",
    )

    records_by_id = _records_by_id(
        selection.get("records"),
        id_field="record_id",
        description="Selection records",
    )

    unknown_decisions = _unknown_ids(decisions, set(records_by_id))
    if unknown_decisions:
        raise ValueError("Unknown career record IDs in decisions: " + ", ".join(unknown_decisions))

    unknown_notes = _unknown_ids(notes, set(records_by_id))
    if unknown_notes:
        raise ValueError("Unknown career record IDs in notes: " + ", ".join(unknown_notes))

    valid_decisions = {"pending", "include", "exclude"}
    changed = False

    for record_id, decision in decisions.items():
        if not isinstance(decision, str) or decision not in valid_decisions:
            raise ValueError(f"Invalid selection decision for {record_id}: {decision!r}")

        record = records_by_id[record_id]
        if record.get("decision") != decision:
            record["decision"] = decision
            changed = True

    for record_id, note in notes.items():
        if not isinstance(note, str):
            raise ValueError(f"Selection notes for {record_id} must be text.")

        normalized_note = note.strip()
        record = records_by_id[record_id]
        if record.get("user_notes", "") != normalized_note:
            record["user_notes"] = normalized_note
            changed = True

    if match_report_reviewed is not None:
        if selection.get("match_report_reviewed") is not match_report_reviewed:
            selection["match_report_reviewed"] = match_report_reviewed
            changed = True

    if changed:
        selection["status"] = "draft"

    if approve:
        if selection.get("match_report_reviewed") is not True:
            raise ValueError("Review the matching report before approving the selection.")

        candidate = dict(selection)
        candidate["status"] = "approved"

        # The core resolver checks pending decisions, empty selections,
        # deleted records, changed record types, and restricted records.
        _approved_records(project_root, candidate)
        selection["status"] = "approved"

    path = _selection_path(project_root, validated_id)
    write_yaml(path, selection, overwrite=True)

    return {
        "job_id": validated_id,
        "selection_path": path,
        "selection": selection,
    }


def list_resume_profiles_for_workspace(
    root: str | Path,
) -> list[dict[str, str]]:
    """List validated resume profiles available in the workspace."""
    project_root = require_initialized_workspace(root)
    return list_resume_profiles(project_root)


def generate_standard_resume(
    root: str | Path,
    job_id: str,
    *,
    profile_id: str = DEFAULT_PROFILE_ID,
    output_formats: tuple[str, ...] | list[str] = ("markdown",),
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate standard resume outputs from an approved selection."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    output_path, manifest_path = generate_resume(
        project_root,
        validated_id,
        overwrite=overwrite,
        profile_id=profile_id,
        output_formats=output_formats,
    )

    return {
        "job_id": validated_id,
        "generation_type": "standard",
        "output_path": output_path,
        "manifest_path": manifest_path,
        "output_formats": list(output_formats),
    }


def review_generated_resume(
    root: str | Path,
    job_id: str,
    *,
    tailored: bool = False,
) -> dict[str, Any]:
    """Run automated integrity and quality checks on generated outputs."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    report_path, report = review_generation(
        project_root,
        validated_id,
        tailored=tailored,
    )

    return {
        "job_id": validated_id,
        "generation_type": "tailored" if tailored else "standard",
        "report_path": report_path,
        "report": report,
    }


def record_resume_human_review(
    root: str | Path,
    job_id: str,
    *,
    reviewer: str,
    decision: str,
    notes: str = "",
    tailored: bool = False,
) -> dict[str, Any]:
    """Record a human review against unchanged generated artifacts."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    report_path, report = record_human_review(
        project_root,
        validated_id,
        reviewer=reviewer,
        decision=decision,
        notes=notes,
        tailored=tailored,
    )

    return {
        "job_id": validated_id,
        "generation_type": "tailored" if tailored else "standard",
        "report_path": report_path,
        "report": report,
    }


def create_resume_priority_draft(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create a priority draft from explicitly approved job sources."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    sources = load_approved_job_sources(project_root, validated_id)
    plan = build_priority_plan(project_root, validated_id)
    _attach_priority_source_metadata(plan, sources)
    plan["archived_requirements"] = []

    path = _priority_path(project_root, validated_id)

    if path.exists() and not overwrite:
        raise ValueError(
            f"Priority plan already exists: {path}. "
            "Use the refresh operation to preserve existing decisions."
        )

    write_yaml(path, plan, overwrite=True)

    return {
        "job_id": validated_id,
        "plan_path": path,
        "plan": plan,
        "source_current": True,
    }


def refresh_resume_priority_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Refresh a priority plan while preserving decisions and archive history.

    Existing priorities and notes are retained for requirements that remain
    in the approved source. All current requirements require fresh review.
    Removed requirements are retained in a permanent acknowledgment archive.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    sources = load_approved_job_sources(project_root, validated_id)
    refreshed = build_priority_plan(project_root, validated_id)

    path = _priority_path(project_root, validated_id)
    existing: dict[str, Any] | None = None

    if path.is_file():
        existing = load_priority_plan(project_root, validated_id)

    old_by_id: dict[str, dict[str, Any]] = {}
    previous_archive: list[dict[str, Any]] = []

    if existing is not None:
        old_by_id = _records_by_id(
            existing.get("requirements"),
            id_field="requirement_id",
            description="Existing priority requirements",
        )

        archive_value = existing.get("archived_requirements", [])
        if not isinstance(archive_value, list):
            raise ValueError("Existing archived priority requirements must be a list.")

        for archived_item in archive_value:
            if not isinstance(archived_item, dict):
                raise ValueError("Every archived priority requirement must be a mapping.")
            previous_archive.append(deepcopy(archived_item))

    refreshed_by_id = _records_by_id(
        refreshed["requirements"],
        id_field="requirement_id",
        description="Refreshed priority requirements",
    )

    # Preserve user choices for requirements that still exist. Even when
    # their text is unchanged, every current requirement must be reviewed
    # again after a refresh so the user explicitly confirms the refreshed plan.
    for requirement_id, new_item in refreshed_by_id.items():
        old_item = old_by_id.get(requirement_id)

        if old_item is None:
            continue

        if old_item.get("priority") in PRIORITIES:
            new_item["priority"] = old_item["priority"]

        old_notes = old_item.get("priority_notes", "")
        if isinstance(old_notes, str):
            new_item["priority_notes"] = old_notes

        new_item["priority_review_status"] = "needs_review"

    # Preserve the complete prior archive. It is historical information,
    # not a transient list of currently removed requirements.
    archive_by_id: dict[str, dict[str, Any]] = {}
    for item in previous_archive:
        requirement_id = item.get("requirement_id")
        if isinstance(requirement_id, str) and requirement_id:
            archive_by_id[requirement_id] = item

    current_ids = set(refreshed_by_id)

    # Newly removed requirements are copied in full from the prior plan.
    for requirement_id, old_item in old_by_id.items():
        if requirement_id in current_ids:
            continue

        if requirement_id in archive_by_id:
            continue

        archived_item = deepcopy(old_item)
        archived_item["acknowledged"] = False
        archived_item["archived_at"] = _utc_timestamp()
        archived_item["archive_reason"] = "removed_from_current_source"
        archive_by_id[requirement_id] = archived_item

    # If a previously archived requirement reappears, retain its historical
    # archive entry and mark that fact without treating the old entry as a
    # current requirement.
    for requirement_id, archived_item in archive_by_id.items():
        if requirement_id in current_ids:
            archived_item["reappeared_in_current_source"] = True

    refreshed["requirements"] = list(refreshed_by_id.values())
    refreshed["archived_requirements"] = list(archive_by_id.values())
    refreshed["review_status"] = "needs_user_review"
    refreshed["refreshed_at"] = _utc_timestamp()
    _attach_priority_source_metadata(refreshed, sources)

    write_yaml(path, refreshed, overwrite=True)

    return {
        "job_id": validated_id,
        "plan_path": path,
        "plan": refreshed,
        "source_current": True,
        "preserved_requirement_count": sum(
            requirement_id in old_by_id for requirement_id in current_ids
        ),
        "new_requirement_count": sum(
            requirement_id not in old_by_id for requirement_id in current_ids
        ),
        "archived_requirement_count": len(refreshed["archived_requirements"]),
    }


def get_resume_priority_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a priority plan and report whether it matches approved sources."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    plan = load_priority_plan(project_root, validated_id)

    source_current, source_error = _priority_source_state(
        project_root,
        validated_id,
        plan,
    )

    archived = plan.get("archived_requirements", [])
    if not isinstance(archived, list):
        archived = []

    unacknowledged_count = sum(
        not isinstance(item, dict) or item.get("acknowledged") is not True for item in archived
    )

    return {
        "job_id": validated_id,
        "plan_path": _priority_path(project_root, validated_id),
        "plan": plan,
        "source_current": source_current,
        "source_error": source_error,
        "archived_count": len(archived),
        "unacknowledged_archive_count": unacknowledged_count,
    }


def update_resume_priority_plan(
    root: str | Path,
    job_id: str,
    *,
    priorities: dict[str, str],
    notes: dict[str, str] | None = None,
    acknowledge_archived: list[str] | None = None,
    mark_reviewed: bool = False,
) -> dict[str, Any]:
    """Save priorities, archive acknowledgments, and optional review status.

    Priority or note changes invalidate the review of every current
    requirement. Archive acknowledgments are recorded individually.
    A plan cannot be marked reviewed unless its source fingerprints are
    current and every archive entry has been acknowledged.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    result = get_resume_priority_plan(project_root, validated_id)
    plan = result["plan"]

    priorities = _validate_mapping(priorities, "Requirement priorities")
    notes = _validate_mapping(
        {} if notes is None else notes,
        "Requirement priority notes",
    )

    if acknowledge_archived is None:
        acknowledge_archived = []

    if not isinstance(acknowledge_archived, list) or any(
        not isinstance(item, str) or not item.strip() for item in acknowledge_archived
    ):
        raise ValueError("Archived requirement acknowledgments must be a list of IDs.")

    if len(acknowledge_archived) != len(set(acknowledge_archived)):
        raise ValueError("Archived requirement acknowledgment IDs must be unique.")

    if not isinstance(mark_reviewed, bool):
        raise ValueError("mark_reviewed must be a boolean.")

    requirements_by_id = _records_by_id(
        plan.get("requirements"),
        id_field="requirement_id",
        description="Priority requirements",
    )
    archived_by_id = _records_by_id(
        plan.get("archived_requirements", []),
        id_field="requirement_id",
        description="Archived priority requirements",
    )

    known_ids = set(requirements_by_id)

    unknown_priorities = _unknown_ids(priorities, known_ids)
    if unknown_priorities:
        raise ValueError("Unknown requirement IDs in priorities: " + ", ".join(unknown_priorities))

    unknown_notes = _unknown_ids(notes, known_ids)
    if unknown_notes:
        raise ValueError("Unknown requirement IDs in notes: " + ", ".join(unknown_notes))

    unknown_archive_ids = _unknown_ids(
        {item: True for item in acknowledge_archived},
        set(archived_by_id),
    )
    if unknown_archive_ids:
        raise ValueError("Unknown archived requirement IDs: " + ", ".join(unknown_archive_ids))

    changed = False

    for requirement_id, priority in priorities.items():
        if not isinstance(priority, str) or priority not in PRIORITIES:
            raise ValueError(f"Invalid priority for {requirement_id}: {priority!r}")

        item = requirements_by_id[requirement_id]
        if item.get("priority") != priority:
            item["priority"] = priority
            changed = True

    for requirement_id, note in notes.items():
        if not isinstance(note, str):
            raise ValueError(f"Priority notes for {requirement_id} must be text.")

        normalized_note = note.strip()
        item = requirements_by_id[requirement_id]

        if item.get("priority_notes", "") != normalized_note:
            item["priority_notes"] = normalized_note
            changed = True

    for requirement_id in acknowledge_archived:
        archived_item = archived_by_id[requirement_id]
        if archived_item.get("acknowledged") is not True:
            archived_item["acknowledged"] = True
            archived_item["acknowledged_at"] = _utc_timestamp()
            changed = True

    if changed:
        for item in requirements_by_id.values():
            item["priority_review_status"] = "needs_review"

        plan["review_status"] = "needs_user_review"

    if mark_reviewed:
        if set(priorities) != known_ids:
            raise ValueError(
                "Review every requirement in this submission "
                "before marking the priority plan reviewed."
            )

        source_current, source_error = _priority_source_state(
            project_root,
            validated_id,
            plan,
        )

        if source_current is not True:
            raise ValueError(
                source_error
                or "Approved job sources are required before the priority "
                "plan can be marked reviewed."
            )

        unacknowledged = [
            requirement_id
            for requirement_id, item in archived_by_id.items()
            if item.get("acknowledged") is not True
        ]
        if unacknowledged:
            raise ValueError(
                "Acknowledge every archived requirement before marking "
                "the priority plan reviewed: " + ", ".join(sorted(unacknowledged))
            )

        for item in requirements_by_id.values():
            item["priority_review_status"] = "reviewed"

        plan["review_status"] = "reviewed"
        validate_priority_plan(plan, validated_id)

    path = _priority_path(project_root, validated_id)
    write_yaml(path, plan, overwrite=True)

    return {
        "job_id": validated_id,
        "plan_path": path,
        "plan": plan,
        "validated": mark_reviewed,
    }


def create_resume_tailoring_draft(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create a tailoring draft from current, reviewed workflow sources."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    _require_current_priority_plan(project_root, validated_id)

    plan_path = create_tailoring_draft(
        project_root,
        validated_id,
        overwrite=overwrite,
    )
    plan = load_tailoring_plan(project_root, validated_id)

    return {
        "job_id": validated_id,
        "plan_path": plan_path,
        "plan": plan,
    }


def get_resume_tailoring_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a tailoring plan and report its source freshness and timestamps."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    plan_path = _tailoring_path(project_root, validated_id)
    plan = load_tailoring_plan(project_root, validated_id)

    source_current, source_changes = _tailoring_source_state(
        project_root,
        validated_id,
        plan,
    )

    try:
        modified_at = datetime.fromtimestamp(
            plan_path.stat().st_mtime,
            tz=UTC,
        ).isoformat()
    except OSError:
        modified_at = None

    return {
        "job_id": validated_id,
        "plan_path": plan_path,
        "plan": plan,
        "source_current": source_current,
        "source_changes": source_changes,
        "created_at": plan.get("created_at"),
        "modified_at": modified_at,
    }


def regenerate_resume_tailoring_draft(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Archive a stale tailoring plan and replace it with a fresh draft.

    The existing file is copied byte-for-byte into the archive before the
    replacement is attempted. The core tailoring writer uses a temporary
    file and atomic replacement, so a failed generation does not destroy
    the original plan.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    plan_path = _tailoring_path(project_root, validated_id)

    if not plan_path.is_file():
        raise ValueError(f"Tailoring plan not found: {plan_path}")

    existing_plan = load_tailoring_plan(project_root, validated_id)
    source_current, source_changes = _tailoring_source_state(
        project_root,
        validated_id,
        existing_plan,
    )

    if source_current:
        raise ValueError(
            "The existing tailoring draft already matches its current sources. "
            "Regeneration is only available for stale drafts."
        )

    # Do not archive or replace the draft unless the current priority plan
    # is itself approved for use in tailoring.
    _require_current_priority_plan(project_root, validated_id)

    archive_directory = project_root / "job-postings" / "tailoring" / "archive" / validated_id
    archive_directory.mkdir(parents=True, exist_ok=True)

    archive_timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    archive_path = archive_directory / f"{validated_id}-{archive_timestamp}.yaml"

    original_bytes = plan_path.read_bytes()

    try:
        with archive_path.open("xb") as archive_file:
            archive_file.write(original_bytes)
    except OSError:
        archive_path.unlink(missing_ok=True)
        raise

    # This operation rechecks selection approval and source validity, then
    # builds a completely new plan with review and approval reset.
    result = create_resume_tailoring_draft(
        project_root,
        validated_id,
        overwrite=True,
    )

    return {
        **result,
        "archive_path": archive_path,
        "replaced_sources": source_changes,
    }


def update_resume_tailoring_plan(
    root: str | Path,
    job_id: str,
    *,
    decisions: dict[str, dict[str, Any]],
    mark_reviewed: bool = False,
    approve: bool = False,
) -> dict[str, Any]:
    """Update item-level tailoring decisions and optionally approve the plan.

    Actual item changes invalidate prior review and approval. The core
    validator remains authoritative for source freshness, complete item
    coverage, wording choices, and factual-anchor preservation.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    result = get_resume_tailoring_plan(project_root, validated_id)
    plan = result["plan"]

    decisions = _validate_mapping(decisions, "Tailoring decisions")

    if not isinstance(mark_reviewed, bool) or not isinstance(approve, bool):
        raise ValueError("Review and approval flags must be booleans.")

    items_by_id = _records_by_id(
        plan.get("items"),
        id_field="item_id",
        description="Tailoring items",
    )

    unknown_ids = _unknown_ids(decisions, set(items_by_id))
    if unknown_ids:
        raise ValueError("Unknown tailoring item IDs: " + ", ".join(unknown_ids))

    allowed_fields = {
        "decision",
        "wording_decision",
        "approved_text",
        "user_notes",
    }
    valid_item_decisions = {"include", "exclude"}
    valid_wording_decisions = {"original", "suggested", "custom"}

    changed_items: set[str] = set()

    for item_id, updates in decisions.items():
        if not isinstance(updates, dict):
            raise ValueError(f"Tailoring updates for {item_id} must be a mapping.")

        invalid_fields = [
            field for field in updates if not isinstance(field, str) or field not in allowed_fields
        ]
        if invalid_fields:
            raise ValueError(
                f"Unsupported tailoring fields for {item_id}: "
                + ", ".join(sorted(repr(field) for field in invalid_fields))
            )

        item = items_by_id[item_id]

        if "decision" in updates:
            decision = updates["decision"]
            if not isinstance(decision, str) or decision not in valid_item_decisions:
                raise ValueError(f"Invalid content decision for {item_id}: {decision!r}")
            if item.get("decision") != decision:
                item["decision"] = decision
                changed_items.add(item_id)

        if "wording_decision" in updates:
            wording = updates["wording_decision"]
            if not isinstance(wording, str) or wording not in valid_wording_decisions:
                raise ValueError(f"Invalid wording decision for {item_id}: {wording!r}")
            if item.get("wording_decision") != wording:
                item["wording_decision"] = wording
                changed_items.add(item_id)

        if "approved_text" in updates:
            approved_text = updates["approved_text"]
            if approved_text is not None and not isinstance(approved_text, str):
                raise ValueError(f"Approved wording for {item_id} must be text or None.")
            if item.get("approved_text") != approved_text:
                item["approved_text"] = approved_text
                changed_items.add(item_id)

        if "user_notes" in updates:
            user_notes = updates["user_notes"]
            if not isinstance(user_notes, str):
                raise ValueError(f"Review notes for {item_id} must be text.")

            normalized_notes = user_notes.strip()
            if item.get("user_notes", "") != normalized_notes:
                item["user_notes"] = normalized_notes
                changed_items.add(item_id)

    if changed_items:
        for item_id in changed_items:
            items_by_id[item_id]["item_review_status"] = "needs_review"

        plan["review_status"] = "needs_user_review"
        plan["approval_status"] = "not_approved"

    if mark_reviewed:
        expected_ids = set(items_by_id)
        supplied_ids = set(decisions)

        if not expected_ids:
            raise ValueError("A tailoring plan with no items cannot be reviewed.")

        if supplied_ids != expected_ids:
            raise ValueError(
                "Review every tailoring item in this submission before marking the plan reviewed."
            )

        for item_id, item in items_by_id.items():
            if item.get("decision") not in valid_item_decisions:
                raise ValueError(f"{item_id} needs an explicit include or exclude decision.")
            item["item_review_status"] = "reviewed"

        plan["review_status"] = "reviewed"

    if approve:
        if not mark_reviewed:
            raise ValueError(
                "The tailoring plan must be reviewed in this submission before it can be approved."
            )

        _require_current_priority_plan(project_root, validated_id)

        plan["approval_status"] = "approved"
        validate_tailoring_plan(project_root, plan, validated_id)

    path = _tailoring_path(project_root, validated_id)
    write_yaml(path, plan, overwrite=True)

    return {
        "job_id": validated_id,
        "plan_path": path,
        "plan": plan,
        "validated": approve,
    }


def validate_resume_tailoring_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load and validate a tailoring plan against its source records."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    _require_current_priority_plan(project_root, validated_id)

    plan = load_tailoring_plan(project_root, validated_id)

    validate_tailoring_plan(
        project_root,
        plan,
        validated_id,
    )

    return {
        "job_id": validated_id,
        "plan_path": _tailoring_path(project_root, validated_id),
        "plan": plan,
        "validated": True,
    }


def generate_tailored_resume(
    root: str | Path,
    job_id: str,
    *,
    profile_id: str = DEFAULT_PROFILE_ID,
    output_formats: tuple[str, ...] | list[str] = ("markdown",),
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate tailored outputs from an approved and validated plan."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    _require_current_priority_plan(project_root, validated_id)
    output_path, manifest_path = generate_tailored_resume_core(
        project_root,
        validated_id,
        profile_id=profile_id,
        output_formats=output_formats,
        overwrite=overwrite,
    )

    return {
        "job_id": validated_id,
        "generation_type": "tailored",
        "output_path": output_path,
        "manifest_path": manifest_path,
        "output_formats": list(output_formats),
    }

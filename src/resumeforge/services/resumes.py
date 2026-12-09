"""Resume Studio services shared by application interfaces."""

from pathlib import Path
from typing import Any

from resumeforge.requirement_prioritization import (
    PRIORITIES,
    create_priority_draft,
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
    """Create a requirement-priority draft for a reviewed job."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    path = create_priority_draft(
        project_root,
        validated_id,
        overwrite=overwrite,
    )
    plan = load_priority_plan(project_root, validated_id)

    return {
        "job_id": validated_id,
        "plan_path": path,
        "plan": plan,
    }


def get_resume_priority_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a job's requirement-priority plan."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    plan = load_priority_plan(project_root, validated_id)

    return {
        "job_id": validated_id,
        "plan_path": _priority_path(project_root, validated_id),
        "plan": plan,
    }


def update_resume_priority_plan(
    root: str | Path,
    job_id: str,
    *,
    priorities: dict[str, str],
    notes: dict[str, str] | None = None,
    mark_reviewed: bool = False,
) -> dict[str, Any]:
    """Save requirement priorities and optionally complete their review.

    Actual priority or note changes invalidate the previous review. An
    unchanged submission preserves the current review state. The plan is
    marked reviewed only when the caller explicitly requests it, submits
    every requirement, and the core validator accepts the result.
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

    if not isinstance(mark_reviewed, bool):
        raise ValueError("mark_reviewed must be a boolean.")

    requirements_by_id = _records_by_id(
        plan.get("requirements"),
        id_field="requirement_id",
        description="Priority requirements",
    )

    known_ids = set(requirements_by_id)

    unknown_priorities = _unknown_ids(priorities, known_ids)
    if unknown_priorities:
        raise ValueError("Unknown requirement IDs in priorities: " + ", ".join(unknown_priorities))

    unknown_notes = _unknown_ids(notes, known_ids)
    if unknown_notes:
        raise ValueError("Unknown requirement IDs in notes: " + ", ".join(unknown_notes))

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

    # A real edit invalidates the previous review for the entire plan.
    # Merely submitting unchanged values does not alter review state.
    if changed:
        for item in requirements_by_id.values():
            item["priority_review_status"] = "needs_review"

        plan["review_status"] = "needs_user_review"

    if mark_reviewed:
        if set(priorities) != known_ids:
            raise ValueError(
                "Review every requirement in this submission before "
                "marking the priority plan reviewed."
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
    """Create a tailoring draft and return its path and loaded contents."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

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
    """Load a job's user-editable tailoring plan."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    plan = load_tailoring_plan(project_root, validated_id)

    return {
        "job_id": validated_id,
        "plan_path": _tailoring_path(project_root, validated_id),
        "plan": plan,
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

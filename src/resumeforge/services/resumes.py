"""Resume Studio services shared by application interfaces."""

from pathlib import Path
from typing import Any

from resumeforge.resume_generation import generate_resume
from resumeforge.resume_profiles import DEFAULT_PROFILE_ID
from resumeforge.resume_review import (
    record_human_review,
    review_generation,
)
from resumeforge.resume_selection import (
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
        "selection_path": (project_root / "job-postings" / "selections" / f"{validated_id}.yaml"),
        "selection": selection,
    }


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
        "plan_path": (project_root / "job-postings" / "tailoring" / f"{validated_id}.yaml"),
        "plan": plan,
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
        "plan_path": (project_root / "job-postings" / "tailoring" / f"{validated_id}.yaml"),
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

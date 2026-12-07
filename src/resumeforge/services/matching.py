"""Job-to-career matching services shared by application interfaces."""

from pathlib import Path
from typing import Any

from resumeforge.matching import load_match_report, match_job
from resumeforge.services.jobs import validate_job_id
from resumeforge.services.workspace import require_initialized_workspace


def match_job_posting(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Match a reviewed job analysis against the career library.

    The underlying matching engine enforces analysis and requirement review,
    classification consistency, and explicit report-overwrite permission.
    """
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    return match_job(
        project_root,
        validated_id,
        overwrite=overwrite,
    )


def get_job_match_report(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load an existing match report for a job posting."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    return load_match_report(project_root, validated_id)

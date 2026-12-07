"""Job posting services shared by application interfaces."""

import re
from pathlib import Path
from typing import Any

import yaml

from resumeforge.job_postings import (
    analyze_posting,
    import_posting,
    list_postings,
)
from resumeforge.services.workspace import require_initialized_workspace

_JOB_ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}-[0-9a-f]{8}\Z")


def validate_job_id(job_id: str) -> str:
    """Validate a generated job ID before using it in a filesystem path."""
    if not isinstance(job_id, str) or not _JOB_ID_PATTERN.fullmatch(job_id):
        raise ValueError(f"Invalid job ID: {job_id!r}")

    return job_id


def list_job_postings(root: str | Path) -> list[dict[str, Any]]:
    """Return imported job posting metadata."""
    project_root = require_initialized_workspace(root)
    return list_postings(project_root)


def get_job_posting(
    root: str | Path,
    job_id: str,
) -> dict[str, Any] | None:
    """Return metadata for one imported job posting."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    return next(
        (
            posting
            for posting in list_postings(project_root)
            if posting.get("job_id") == validated_id
        ),
        None,
    )


def import_job_posting(
    root: str | Path,
    *,
    title: str,
    company: str = "",
    location: str = "",
    url: str = "",
    source_file: str | Path | None = None,
    pasted_text: str | None = None,
) -> dict[str, Any]:
    """Import a job posting while preserving its original source."""
    project_root = require_initialized_workspace(root)

    source_path = Path(source_file).expanduser() if source_file is not None else None

    return import_posting(
        project_root,
        title=title,
        company=company,
        location=location,
        url=url,
        source_file=source_path,
        pasted_text=pasted_text,
    )


def analyze_job_posting(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Create a deterministic draft analysis for an imported job posting."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    return analyze_posting(project_root, validated_id)


def get_job_analysis(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load the analysis draft for a job posting."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)

    analysis_path = project_root / "job-postings" / "analyzed" / f"{validated_id}.yaml"

    if not analysis_path.is_file():
        raise FileNotFoundError(f"No analysis exists for job posting {validated_id}.")

    with analysis_path.open("r", encoding="utf-8") as stream:
        analysis = yaml.safe_load(stream)

    if not isinstance(analysis, dict):
        raise ValueError(f"Job analysis for {validated_id} is not a valid mapping.")

    if analysis.get("job_id") != validated_id:
        raise ValueError(f"Job analysis ID does not match requested job {validated_id}.")

    return analysis

"""Job posting services shared by application interfaces."""

import os
import re
import tempfile
from pathlib import Path
from typing import Any

import yaml

from resumeforge.job_postings import (
    CATEGORY_KEYWORDS,
    analyze_posting,
    import_posting,
    list_postings,
)
from resumeforge.services.workspace import require_initialized_workspace

_JOB_ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}-[0-9a-f]{8}\Z")
_REQUIREMENT_ID_PATTERN = re.compile(r"REQ-[A-Fa-f0-9]{8,32}\Z")
_TAG_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,49}\Z")

VALID_CLASSIFICATIONS = {"required", "preferred", "inferred"}
VALID_CATEGORIES = {*CATEGORY_KEYWORDS, "other"}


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


def _analysis_path(project_root: Path, job_id: str) -> Path:
    return project_root / "job-postings" / "analyzed" / f"{job_id}.yaml"


def _write_yaml_atomically(path: Path, data: dict[str, Any]) -> None:
    """Write YAML through a temporary sibling file before replacing the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: str | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_path = stream.name
            yaml.safe_dump(
                data,
                stream,
                sort_keys=False,
                allow_unicode=True,
            )
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass


def _update_posting_analysis_status(
    project_root: Path,
    job_id: str,
    status: str,
) -> None:
    """Keep the incoming posting's summary status in sync with its analysis."""
    metadata_path = project_root / "job-postings" / "incoming" / job_id / "posting.yaml"

    if not metadata_path.is_file():
        raise FileNotFoundError(f"Imported job posting not found: {job_id}")

    try:
        metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Unable to read posting metadata: {exc}") from exc

    if not isinstance(metadata, dict) or metadata.get("job_id") != job_id:
        raise ValueError("Posting metadata is invalid or has a mismatched job ID.")

    metadata["analysis_status"] = status
    _write_yaml_atomically(metadata_path, metadata)


def get_job_analysis(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load the analysis draft for a job posting."""
    project_root = require_initialized_workspace(root)
    validated_id = validate_job_id(job_id)
    analysis_path = _analysis_path(project_root, validated_id)

    if not analysis_path.is_file():
        raise FileNotFoundError(f"No analysis exists for job posting {validated_id}.")

    try:
        analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Unable to read job analysis: {exc}") from exc

    if not isinstance(analysis, dict):
        raise ValueError(f"Job analysis for {validated_id} is not a valid mapping.")

    if analysis.get("job_id") != validated_id:
        raise ValueError(f"Job analysis ID does not match requested job {validated_id}.")

    return analysis


def _validate_requirement_text(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Requirement wording must be text.")

    value = value.strip()

    if not value:
        raise ValueError("Requirement wording cannot be empty.")

    if len(value) > 2000:
        raise ValueError("Requirement wording cannot exceed 2,000 characters.")

    return value


def _validate_choice(value: str, allowed: set[str], field: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ValueError(f"Invalid {field}: {value!r}. Allowed values: {choices}.")

    return value


def _validate_string_list(
    values: list[str],
    *,
    field: str,
    allowed: set[str] | None = None,
    pattern: re.Pattern[str] | None = None,
    max_items: int = 50,
) -> list[str]:
    if not isinstance(values, list):
        raise ValueError(f"{field} must be a list.")

    if len(values) > max_items:
        raise ValueError(f"{field} cannot contain more than {max_items} items.")

    cleaned: list[str] = []
    seen: set[str] = set()

    for raw_value in values:
        if not isinstance(raw_value, str):
            raise ValueError(f"Every {field} entry must be text.")

        value = raw_value.strip().lower()

        if not value:
            continue

        if len(value) > 50:
            raise ValueError(f"Entries in {field} cannot exceed 50 characters.")

        if allowed is not None and value not in allowed:
            raise ValueError(f"Invalid {field} entry: {value!r}.")

        if pattern is not None and not pattern.fullmatch(value):
            raise ValueError(
                f"Invalid {field} entry: {value!r}. "
                "Use lowercase letters, numbers, hyphens, or underscores."
            )

        if value not in seen:
            cleaned.append(value)
            seen.add(value)

    return cleaned


def update_job_requirement(
    root: str | Path,
    job_id: str,
    requirement_id: str,
    *,
    text: str,
    classification: str,
    category: str,
    categories: list[str],
    skill_tags: list[str],
    user_notes: str = "",
    resolve_conflict: bool = False,
    mark_reviewed: bool = False,
) -> dict[str, Any]:
    """Update and optionally review one extracted job requirement.

    Editing any field resets its review state unless the caller explicitly
    marks the submitted requirement as reviewed. A detected classification
    conflict is cleared only when resolve_conflict is explicitly true.
    """
    project_root = require_initialized_workspace(root)
    validated_job_id = validate_job_id(job_id)

    if not isinstance(requirement_id, str) or not _REQUIREMENT_ID_PATTERN.fullmatch(requirement_id):
        raise ValueError(f"Invalid requirement ID: {requirement_id!r}")

    if not isinstance(resolve_conflict, bool):
        raise ValueError("Conflict resolution must be a boolean.")

    if not isinstance(mark_reviewed, bool):
        raise ValueError("Review status must be a boolean.")

    cleaned_text = _validate_requirement_text(text)
    cleaned_classification = _validate_choice(
        classification,
        VALID_CLASSIFICATIONS,
        "classification",
    )
    cleaned_category = _validate_choice(
        category,
        VALID_CATEGORIES,
        "category",
    )
    cleaned_categories = _validate_string_list(
        categories,
        field="categories",
        allowed=VALID_CATEGORIES,
    )
    cleaned_tags = _validate_string_list(
        skill_tags,
        field="skill tags",
        pattern=_TAG_PATTERN,
    )

    if not cleaned_categories:
        cleaned_categories = [cleaned_category]

    if len(user_notes) > 4000:
        raise ValueError("Review notes cannot exceed 4,000 characters.")

    cleaned_notes = user_notes.strip()

    analysis = get_job_analysis(project_root, validated_job_id)
    requirements = analysis.get("requirements")

    if not isinstance(requirements, list):
        raise ValueError("Job analysis requirements must be a list.")

    requirement = next(
        (
            item
            for item in requirements
            if isinstance(item, dict) and item.get("requirement_id") == requirement_id
        ),
        None,
    )

    if requirement is None:
        raise ValueError(f"Requirement not found: {requirement_id}")

    requirement["text"] = cleaned_text
    requirement["classification"] = cleaned_classification
    requirement["category"] = cleaned_category
    requirement["categories"] = cleaned_categories
    requirement["skill_tags"] = cleaned_tags
    requirement["user_notes"] = cleaned_notes

    if requirement.get("classification_conflict") is True and resolve_conflict:
        requirement["classification_conflict"] = False

    requirement["review_status"] = "reviewed" if mark_reviewed else "needs_review"

    analysis["analysis_status"] = "draft_needs_review"
    analysis["requirement_count"] = len(requirements)

    _write_yaml_atomically(
        _analysis_path(project_root, validated_job_id),
        analysis,
    )
    _update_posting_analysis_status(
        project_root,
        validated_job_id,
        "draft_needs_review",
    )

    return requirement


def approve_job_analysis(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Approve an analysis only after every requirement passes review."""
    project_root = require_initialized_workspace(root)
    validated_job_id = validate_job_id(job_id)
    analysis = get_job_analysis(project_root, validated_job_id)

    if analysis.get("analysis_version") != 3:
        raise ValueError("Unsupported job analysis version.")

    requirements = analysis.get("requirements")

    if not isinstance(requirements, list) or not requirements:
        raise ValueError("The analysis must contain at least one requirement before approval.")

    seen_ids: set[str] = set()

    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise ValueError("Every requirement must be a valid mapping.")

        requirement_id = requirement.get("requirement_id")

        if not isinstance(requirement_id, str) or not requirement_id:
            raise ValueError("Every requirement must have a requirement ID.")

        if requirement_id in seen_ids:
            raise ValueError(f"Duplicate requirement ID: {requirement_id}")

        seen_ids.add(requirement_id)

        if requirement.get("review_status") != "reviewed":
            raise ValueError(f"{requirement_id} still needs review.")

        if requirement.get("classification_conflict") is True:
            raise ValueError(f"{requirement_id} has an unresolved classification conflict.")

        if requirement.get("classification") not in VALID_CLASSIFICATIONS:
            raise ValueError(f"{requirement_id} has an invalid classification.")

        _validate_requirement_text(requirement.get("text"))

        if requirement.get("category") not in VALID_CATEGORIES:
            raise ValueError(f"{requirement_id} has an invalid category.")

        for field in ("categories", "skill_tags"):
            if not isinstance(requirement.get(field, []), list):
                raise ValueError(f"{requirement_id} has an invalid {field} field.")

    analysis["analysis_status"] = "reviewed"
    analysis["requirement_count"] = len(requirements)

    _write_yaml_atomically(
        _analysis_path(project_root, validated_job_id),
        analysis,
    )
    _update_posting_analysis_status(
        project_root,
        validated_job_id,
        "reviewed",
    )

    return analysis

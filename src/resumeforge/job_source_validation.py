"""Shared validation for approved job-analysis and matching sources.

Resume Studio uses these checks before creating or refreshing requirement
priority plans. The matching engine and lower-level prioritization tools retain
their own validation; this module provides the stricter approval gate required
by the interactive workflow.

A match report's review acknowledgment is valid only for the exact report
contents that were reviewed. Changes to the report invalidate that
acknowledgment automatically.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from resumeforge.services.jobs import VALID_CATEGORIES, VALID_CLASSIFICATIONS


class JobSourceValidationError(ValueError):
    """Raised when approved job source data is unavailable or stale."""


ANALYSIS_REQUIREMENT_FIELDS = (
    "requirement_id",
    "text",
    "classification",
    "category",
    "categories",
    "skill_tags",
)

REPORT_COMPARISON_FIELDS = (
    "text",
    "classification",
    "category",
    "categories",
    "skill_tags",
)


def _safe_job_id(job_id: str) -> str:
    """Validate a job ID before using it in a workspace path."""
    if not isinstance(job_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*",
        job_id,
    ):
        raise JobSourceValidationError("Invalid job ID.")

    return job_id


def _read_mapping(path: Path, description: str) -> dict[str, Any]:
    """Read a YAML mapping and report useful source-validation errors."""
    if not path.is_file():
        raise JobSourceValidationError(f"{description} not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise JobSourceValidationError(f"Unable to read {description}: {exc}") from exc

    if not isinstance(document, dict):
        raise JobSourceValidationError(f"{description} must be a YAML mapping.")

    return document


def _stable_fingerprint(document: Any) -> str:
    """Return a deterministic SHA-256 fingerprint for JSON-compatible data."""
    serialized = json.dumps(
        document,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def match_report_fingerprint(report: dict[str, Any]) -> str:
    """Fingerprint report contents while excluding review metadata.

    The review status and its stored fingerprint must not be part of the
    content being fingerprinted; otherwise the act of recording a review
    would change the fingerprint.
    """
    if not isinstance(report, dict):
        raise JobSourceValidationError("Matching report must be a mapping.")

    content = {
        key: value
        for key, value in report.items()
        if key not in {"review_status", "reviewed_report_sha256"}
    }
    return _stable_fingerprint(content)


def match_report_has_current_review(report: dict[str, Any]) -> bool:
    """Return whether the report carries a valid review acknowledgment."""
    if not isinstance(report, dict):
        return False

    if report.get("review_status") != "reviewed":
        return False

    stored_fingerprint = report.get("reviewed_report_sha256")
    if not isinstance(stored_fingerprint, str) or not stored_fingerprint:
        return False

    try:
        return stored_fingerprint == match_report_fingerprint(report)
    except (TypeError, ValueError):
        return False


def analysis_is_ready(analysis: dict[str, Any] | None) -> bool:
    """Check the same analysis approval conditions used by Job Workspace."""
    if not isinstance(analysis, dict):
        return False

    if analysis.get("analysis_status") != "reviewed":
        return False

    requirements = analysis.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        return False

    seen_ids: set[str] = set()

    for requirement in requirements:
        if not isinstance(requirement, dict):
            return False

        requirement_id = requirement.get("requirement_id")
        if not isinstance(requirement_id, str) or not requirement_id:
            return False

        if requirement_id in seen_ids:
            return False
        seen_ids.add(requirement_id)

        if requirement.get("review_status") != "reviewed":
            return False

        if requirement.get("classification_conflict") is True:
            return False

        if requirement.get("classification") not in VALID_CLASSIFICATIONS:
            return False

        if requirement.get("category") not in VALID_CATEGORIES:
            return False

        if not isinstance(requirement.get("text"), str):
            return False

        if not requirement["text"].strip():
            return False

    return True


def match_report_is_stale(
    analysis: dict[str, Any] | None,
    report: dict[str, Any] | None,
) -> bool:
    """Compare the report's matching inputs with the current analysis."""
    if not isinstance(analysis, dict) or not isinstance(report, dict):
        return True

    if analysis.get("analysis_status") != "reviewed":
        return True

    if report.get("source_analysis_version") != analysis.get("analysis_version"):
        return True

    analysis_requirements = analysis.get("requirements")
    report_requirements = report.get("requirements")

    if not isinstance(analysis_requirements, list):
        return True

    if not isinstance(report_requirements, list):
        return True

    if len(analysis_requirements) != len(report_requirements):
        return True

    report_by_id: dict[str, dict[str, Any]] = {}

    for item in report_requirements:
        if not isinstance(item, dict):
            return True

        requirement_id = item.get("requirement_id")
        if not isinstance(requirement_id, str) or not requirement_id:
            return True

        if requirement_id in report_by_id:
            return True

        report_by_id[requirement_id] = item

    if len(report_by_id) != len(report_requirements):
        return True

    for requirement in analysis_requirements:
        if not isinstance(requirement, dict):
            return True

        requirement_id = requirement.get("requirement_id")
        report_item = report_by_id.get(requirement_id)

        if report_item is None:
            return True

        for field in REPORT_COMPARISON_FIELDS:
            report_field = "requirement_text" if field == "text" else field
            default = [] if field in {"categories", "skill_tags"} else None

            if requirement.get(field, default) != report_item.get(
                report_field,
                default,
            ):
                return True

    return False


def analysis_fingerprint(analysis: dict[str, Any]) -> str:
    """Fingerprint the analysis fields that affect requirement priorities."""
    requirements = analysis.get("requirements")

    if not isinstance(requirements, list):
        raise JobSourceValidationError("Job analysis requirements must be a list.")

    normalized_requirements: list[dict[str, Any]] = []

    for item in requirements:
        if not isinstance(item, dict):
            raise JobSourceValidationError("Every job-analysis requirement must be a mapping.")

        normalized_requirements.append(
            {
                field: item.get(
                    field,
                    [] if field in {"categories", "skill_tags"} else None,
                )
                for field in ANALYSIS_REQUIREMENT_FIELDS
            }
        )

    return _stable_fingerprint(
        {
            "job_id": analysis.get("job_id"),
            "analysis_version": analysis.get("analysis_version"),
            "requirements": normalized_requirements,
        }
    )


def load_approved_job_sources(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load and validate the current approved analysis and matching report.

    This is the strict Resume Studio approval gate. Lower-level matching and
    prioritization utilities may have different compatibility requirements.
    """
    validated_id = _safe_job_id(job_id)
    project_root = Path(root).expanduser().resolve()

    analysis_path = project_root / "job-postings" / "analyzed" / f"{validated_id}.yaml"
    report_path = project_root / "job-postings" / "matches" / f"{validated_id}.yaml"

    analysis = _read_mapping(analysis_path, "Job analysis")
    report = _read_mapping(report_path, "Matching report")

    if analysis.get("job_id") != validated_id:
        raise JobSourceValidationError("Job analysis ID does not match the requested job.")

    if analysis.get("analysis_version") != 3:
        raise JobSourceValidationError("Unsupported job analysis version. Expected version 3.")

    if not analysis_is_ready(analysis):
        raise JobSourceValidationError(
            "The job analysis must be fully reviewed before creating or refreshing a priority plan."
        )

    if report.get("job_id") != validated_id:
        raise JobSourceValidationError("Matching report ID does not match the requested job.")

    if match_report_is_stale(analysis, report):
        raise JobSourceValidationError(
            "The matching report is stale. Re-run matching against the "
            "current reviewed job analysis before continuing."
        )

    if not match_report_has_current_review(report):
        raise JobSourceValidationError(
            "The matching report must be reviewed again before creating "
            "or refreshing a priority plan."
        )

    return {
        "job_id": validated_id,
        "analysis": analysis,
        "report": report,
        "analysis_path": analysis_path,
        "report_path": report_path,
        "analysis_fingerprint": analysis_fingerprint(analysis),
        "match_report_fingerprint": match_report_fingerprint(report),
    }


def priority_plan_is_current(
    plan: dict[str, Any] | None,
    sources: dict[str, Any],
) -> bool:
    """Return whether a saved priority plan references the current sources.

    Plans created before source fingerprints were introduced are deliberately
    considered stale. They must be refreshed once before they can be used by
    the stricter Resume Studio workflow.
    """
    if not isinstance(plan, dict) or not isinstance(sources, dict):
        return False

    return (
        plan.get("source_analysis_version") == sources["analysis"].get("analysis_version")
        and plan.get("source_analysis_fingerprint") == sources.get("analysis_fingerprint")
        and plan.get("source_match_report_fingerprint") == sources.get("match_report_fingerprint")
    )

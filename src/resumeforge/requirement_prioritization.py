"""User-reviewed priority assignments for job requirements.

Requirement classification and tailoring priority are deliberately separate:
- classification describes what the employer's wording communicates
- priority describes how much emphasis the user wants to give it

This module creates a job-specific working plan. It never modifies the
original job analysis, matching report, or master career records.
"""

from __future__ import annotations

import argparse
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

PRIORITIZATION_VERSION = 1

CLASSIFICATIONS = {"required", "preferred", "inferred"}
PRIORITIES = {"high", "medium", "low"}

DEFAULT_PRIORITIES = {
    "required": "high",
    "preferred": "medium",
    "inferred": "medium",
}


class RequirementPrioritizationError(Exception):
    """Raised when a requirement priority plan is invalid or unavailable."""


def _safe_job_id(job_id: str) -> str:
    """Reject job IDs that could escape the workspace directories."""
    if not isinstance(job_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*",
        job_id,
    ):
        raise RequirementPrioritizationError(
            "Invalid job ID. Use letters, numbers, periods, underscores, "
            "and hyphens; the first character must be alphanumeric."
        )

    return job_id


def _load_yaml(path: Path, description: str) -> dict[str, Any]:
    if not path.is_file():
        raise RequirementPrioritizationError(f"{description} not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise RequirementPrioritizationError(f"Unable to read {description}: {error}") from error

    if not isinstance(document, dict):
        raise RequirementPrioritizationError(f"{description} must be a YAML mapping.")

    return document


def _write_yaml(
    path: Path,
    document: dict[str, Any],
    *,
    overwrite: bool,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise RequirementPrioritizationError(
            f"Priority plan already exists: {path}. "
            "Use --overwrite only when you intend to replace it."
        )

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    try:
        temporary_path.write_text(
            yaml.safe_dump(
                document,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            ),
            encoding="utf-8",
            newline="\n",
        )
        temporary_path.replace(path)
    except OSError as error:
        temporary_path.unlink(missing_ok=True)
        raise RequirementPrioritizationError(f"Unable to write priority plan: {error}") from error


def _priority_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "priorities" / f"{job_id}.yaml"


def build_priority_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Build a new priority plan in memory without writing or overwriting it.

    This function intentionally preserves the core builder's existing source
    compatibility. Resume Studio applies stricter source-approval checks at
    its service boundary before calling this function.
    """
    job_id = _safe_job_id(job_id)
    project_root = Path(root).expanduser().resolve()

    analysis_path = project_root / "job-postings" / "analyzed" / f"{job_id}.yaml"
    match_path = project_root / "job-postings" / "matches" / f"{job_id}.yaml"

    analysis = _load_yaml(analysis_path, "Reviewed job analysis")
    report = _load_yaml(match_path, "Matching report")

    if analysis.get("job_id") != job_id:
        raise RequirementPrioritizationError("Job analysis ID does not match the requested job.")

    if analysis.get("analysis_version") != 3:
        raise RequirementPrioritizationError(
            "Unsupported job analysis version. Expected version 3."
        )

    if analysis.get("analysis_status") != "reviewed":
        raise RequirementPrioritizationError("Job analysis must be reviewed before prioritization.")

    if report.get("job_id") != job_id:
        raise RequirementPrioritizationError("Matching report ID does not match the requested job.")

    analysis_requirements = analysis.get("requirements")
    matched_requirements = report.get("requirements")

    if not isinstance(analysis_requirements, list):
        raise RequirementPrioritizationError("Job analysis requirements must be a list.")

    if not isinstance(matched_requirements, list):
        raise RequirementPrioritizationError("Matching report requirements must be a list.")

    matches_by_id: dict[str, dict[str, Any]] = {}

    for item in matched_requirements:
        if not isinstance(item, dict):
            raise RequirementPrioritizationError(
                "Every matching-report requirement must be a mapping."
            )

        requirement_id = item.get("requirement_id")

        if not isinstance(requirement_id, str) or not requirement_id:
            raise RequirementPrioritizationError(
                "A matching-report requirement has no valid requirement_id."
            )

        if requirement_id in matches_by_id:
            raise RequirementPrioritizationError(
                f"Duplicate matching-report requirement ID: {requirement_id}"
            )

        matches_by_id[requirement_id] = item

    requirements: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for item in analysis_requirements:
        if not isinstance(item, dict):
            raise RequirementPrioritizationError(
                "Every job-analysis requirement must be a mapping."
            )

        requirement_id = item.get("requirement_id")
        classification = item.get("classification")

        if not isinstance(requirement_id, str) or not requirement_id:
            raise RequirementPrioritizationError(
                "A job-analysis requirement has no valid requirement_id."
            )

        if requirement_id in seen_ids:
            raise RequirementPrioritizationError(
                f"Duplicate job-analysis requirement ID: {requirement_id}"
            )

        seen_ids.add(requirement_id)

        if item.get("review_status") != "reviewed":
            raise RequirementPrioritizationError(f"{requirement_id} has not been reviewed.")

        if item.get("classification_conflict") is True:
            raise RequirementPrioritizationError(
                f"{requirement_id} has an unresolved classification conflict."
            )

        if classification not in CLASSIFICATIONS:
            raise RequirementPrioritizationError(f"{requirement_id} has an invalid classification.")

        if requirement_id not in matches_by_id:
            raise RequirementPrioritizationError(
                f"{requirement_id} is missing from the matching report."
            )

        match_item = matches_by_id[requirement_id]

        if match_item.get("requirement_text") != item.get("text"):
            raise RequirementPrioritizationError(
                f"Requirement text differs between analysis and matching "
                f"report for {requirement_id}."
            )

        requirements.append(
            {
                "requirement_id": requirement_id,
                "text": item["text"],
                "classification": classification,
                "category": item.get("category", "other"),
                "categories": item.get("categories", []),
                "skill_tags": item.get("skill_tags", []),
                "match_classification": match_item.get(
                    "match_classification",
                    "insufficient",
                ),
                "initial_priority": DEFAULT_PRIORITIES[classification],
                "priority": DEFAULT_PRIORITIES[classification],
                "priority_review_status": "needs_review",
                "priority_notes": "",
            }
        )

    unmatched_ids = set(matches_by_id) - seen_ids

    if unmatched_ids:
        raise RequirementPrioritizationError(
            "Matching report contains requirements absent from the job "
            "analysis: " + ", ".join(sorted(unmatched_ids))
        )

    return {
        "prioritization_version": PRIORITIZATION_VERSION,
        "job_id": job_id,
        "created_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "review_status": "needs_user_review",
        "source_analysis": str(analysis_path.relative_to(project_root)),
        "source_match_report": str(match_path.relative_to(project_root)),
        "priority_definitions": {
            "high": (
                "Give this requirement substantial emphasis when "
                "selecting and presenting relevant evidence."
            ),
            "medium": ("Consider this requirement when selecting and ordering relevant evidence."),
            "low": ("Include relevant evidence when useful and space permits."),
        },
        "classification_definitions": {
            "required": "Explicitly mandatory in the job posting.",
            "preferred": "Explicitly desirable but not mandatory.",
            "inferred": (
                "Likely relevant based on context, but not "
                "explicitly stated as mandatory or preferred."
            ),
        },
        "requirements": requirements,
        "instructions": (
            "Review every requirement. Adjust priority as appropriate, "
            "set each priority_review_status to reviewed, and set the "
            "top-level review_status to reviewed when finished. "
            "Do not change classification to express priority. "
            "This file does not approve career content or modify "
            "master career records."
        ),
    }


def create_priority_draft(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> Path:
    """Create and save a user-editable priority plan."""
    project_root = Path(root).expanduser().resolve()
    validated_id = _safe_job_id(job_id)
    plan = build_priority_plan(project_root, validated_id)

    path = _priority_path(project_root, validated_id)
    _write_yaml(path, plan, overwrite=overwrite)
    return path


def load_priority_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a priority plan and verify its identity and structure."""
    job_id = _safe_job_id(job_id)
    project_root = Path(root).expanduser().resolve()
    path = _priority_path(project_root, job_id)
    plan = _load_yaml(path, "Requirement priority plan")

    if plan.get("prioritization_version") != PRIORITIZATION_VERSION:
        raise RequirementPrioritizationError("Unsupported requirement prioritization version.")

    if plan.get("job_id") != job_id:
        raise RequirementPrioritizationError(
            "Priority plan job_id does not match the requested job."
        )

    if not isinstance(plan.get("requirements"), list):
        raise RequirementPrioritizationError("Priority plan requirements must be a list.")

    return plan


def validate_priority_plan(
    plan: dict[str, Any],
    job_id: str | None = None,
) -> None:
    """Require explicit review of every priority before tailoring."""
    if not isinstance(plan, dict):
        raise RequirementPrioritizationError("Priority plan must be a YAML mapping.")

    if plan.get("prioritization_version") != PRIORITIZATION_VERSION:
        raise RequirementPrioritizationError("Unsupported requirement prioritization version.")

    if job_id is not None and plan.get("job_id") != _safe_job_id(job_id):
        raise RequirementPrioritizationError(
            "Priority plan job_id does not match the requested job."
        )

    if plan.get("review_status") != "reviewed":
        raise RequirementPrioritizationError("Priority plan has not been reviewed.")

    requirements = plan.get("requirements")

    if not isinstance(requirements, list):
        raise RequirementPrioritizationError("Priority plan requirements must be a list.")

    seen_ids: set[str] = set()

    for item in requirements:
        if not isinstance(item, dict):
            raise RequirementPrioritizationError("Every priority requirement must be a mapping.")

        requirement_id = item.get("requirement_id")

        if not isinstance(requirement_id, str) or not requirement_id:
            raise RequirementPrioritizationError(
                "A priority requirement has no valid requirement_id."
            )

        if requirement_id in seen_ids:
            raise RequirementPrioritizationError(
                f"Duplicate priority requirement ID: {requirement_id}"
            )

        seen_ids.add(requirement_id)

        if item.get("classification") not in CLASSIFICATIONS:
            raise RequirementPrioritizationError(f"{requirement_id} has an invalid classification.")

        if item.get("priority") not in PRIORITIES:
            raise RequirementPrioritizationError(f"{requirement_id} has an invalid priority.")

        if item.get("priority_review_status") != "reviewed":
            raise RequirementPrioritizationError(
                f"{requirement_id} priority has not been reviewed."
            )

        if not isinstance(item.get("text"), str) or not item["text"].strip():
            raise RequirementPrioritizationError(f"{requirement_id} has no valid requirement text.")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeforge-priorities",
        description="Create and validate job requirement priority plans.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="ResumeForge workspace root.",
    )

    commands = parser.add_subparsers(dest="command", required=True)

    draft_parser = commands.add_parser(
        "draft",
        help="Create a priority plan for a reviewed job posting.",
    )
    draft_parser.add_argument("job_id")
    draft_parser.add_argument("--overwrite", action="store_true")

    show_parser = commands.add_parser(
        "show",
        help="Display a requirement priority plan.",
    )
    show_parser.add_argument("job_id")

    commands.add_parser(
        "validate",
        help="Check that every requirement priority has been reviewed.",
    ).add_argument("job_id")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "draft":
            path = create_priority_draft(
                args.root,
                args.job_id,
                overwrite=args.overwrite,
            )
            print(f"Requirement priority draft created: {path}")
            print("Review the YAML before continuing.")
            return 0

        plan = load_priority_plan(args.root, args.job_id)

        if args.command == "show":
            print(
                yaml.safe_dump(
                    plan,
                    sort_keys=False,
                    allow_unicode=True,
                )
            )
            return 0

        validate_priority_plan(plan, args.job_id)
        print(f"Requirement priority plan reviewed: {args.job_id}")
        return 0

    except RequirementPrioritizationError as error:
        parser.exit(2, f"Error: {error}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

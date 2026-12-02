"""Evidence-based matching between reviewed job requirements and career records."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from resumeforge.record_store import load_records


class MatchingError(Exception):
    """Raised when a matching operation cannot be completed."""


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
    "you",
    "your",
    "we",
    "our",
    "this",
    "that",
    "have",
    "has",
    "had",
    "will",
    "would",
    "should",
    "must",
    "can",
    "ability",
    "knowledge",
    "experience",
    "years",
    "year",
    "minimum",
    "preferred",
    "required",
    "desired",
    "including",
    "such",
    "related",
    "equivalent",
    "administration",
    "understanding",
    "familiarity",
    "proficiency",
    "skills",
    "skill",
    "responsibilities",
    "responsibility",
}

TAG_ALIASES = {
    "windows_server": (
        "windows server",
        "windows server administration",
    ),
    "windows": (
        "windows",
        "microsoft windows",
    ),
    "linux": (
        "linux",
        "linux administration",
    ),
    "networking": (
        "networking",
        "network administration",
        "network infrastructure",
    ),
    "troubleshooting": (
        "troubleshooting",
        "troubleshoot",
        "diagnose",
        "problem resolution",
    ),
    "system_administration": (
        "system administration",
        "systems administration",
        "systems administrator",
        "system administrator",
        "administration",
    ),
    "python": ("python",),
    "powershell": ("powershell",),
    "virtualization": (
        "virtualization",
        "virtual machine",
        "hypervisor",
    ),
    "cloud": (
        "cloud computing",
        "cloud infrastructure",
        "cloud services",
    ),
    "cybersecurity": (
        "cybersecurity",
        "cyber security",
        "information security",
    ),
    "database": (
        "database",
        "sql",
        "database administration",
    ),
}

CATEGORY_RECORD_TYPES = {
    "education": {"education"},
    "certification": {"certification"},
    "experience": {
        "employment",
        "achievement",
        "project",
        "volunteer",
    },
    "technical_skill": {
        "skill",
        "achievement",
        "project",
        "employment",
        "volunteer",
    },
    "responsibility": {
        "employment",
        "volunteer",
        "achievement",
        "project",
    },
    "other": {
        "employment",
        "achievement",
        "education",
        "certification",
        "skill",
        "project",
        "volunteer",
    },
}


def _normalize(value: str) -> str:
    """Normalize text for deterministic comparison."""
    value = value.lower()
    value = re.sub(r"[^a-z0-9+#.]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _tokens(value: str) -> set[str]:
    """Return meaningful words from a string."""
    return {
        token for token in _normalize(value).split() if token not in STOPWORDS and len(token) > 1
    }


def _record_text(record_type: str, record: dict[str, Any]) -> str:
    """Build searchable text from supported career-record fields."""
    fields = {
        "employment": (
            "employer",
            "job_title",
            "location",
            "description",
            "responsibilities",
        ),
        "achievement": (
            "title",
            "summary",
            "skills",
            "technologies",
            "outcomes",
        ),
        "education": (
            "institution",
            "credential",
            "field_of_study",
            "description",
        ),
        "certification": (
            "name",
            "issuer",
            "status",
        ),
        "skill": (
            "name",
            "category",
            "proficiency",
        ),
        "project": (
            "name",
            "summary",
            "role",
            "technologies",
            "skills",
            "outcomes",
        ),
        "volunteer": (
            "organization",
            "role",
            "description",
            "responsibilities",
        ),
    }

    values: list[str] = []

    for field in fields.get(record_type, ()):
        value = record.get(field)

        if isinstance(value, list):
            values.extend(str(item) for item in value if item is not None)
        elif value is not None:
            values.append(str(value))

    return " ".join(values)


def _record_matches_category(
    record_type: str,
    categories: list[str],
) -> bool:
    """Check whether a record type is relevant to a requirement."""
    if not categories or "other" in categories:
        return True

    return any(record_type in CATEGORY_RECORD_TYPES.get(category, set()) for category in categories)


def _tag_matches(tag: str, searchable_text: str) -> bool:
    """Check whether a normalized skill tag occurs in record text."""
    aliases = TAG_ALIASES.get(tag, (tag.replace("_", " "),))

    normalized = f" {_normalize(searchable_text)} "

    return any(f" {_normalize(alias)} " in normalized for alias in aliases)


def _get_record_evidence(
    record_id: str,
    record: dict[str, Any],
    evidence_records: list[tuple[str, Path, dict[str, Any]]],
) -> list[str]:
    """Find evidence explicitly associated with a career record."""
    evidence_ids = set(record.get("evidence_ids", []))

    for _, _, evidence in evidence_records:
        supports = evidence.get("supports_record_ids", [])

        if record_id in supports:
            evidence_ids.add(evidence.get("record_id"))

    available: set[str] = set()

    for _, _, evidence in evidence_records:
        evidence_id = evidence.get("record_id")

        if evidence_id in evidence_ids and evidence.get("privacy") != "restricted":
            available.add(evidence_id)

    return sorted(evidence_id for evidence_id in evidence_ids if evidence_id in available)


def _evaluate_record(
    requirement: dict[str, Any],
    record_type: str,
    record: dict[str, Any],
    evidence_records: list[tuple[str, Path, dict[str, Any]]],
) -> dict[str, Any] | None:
    """Evaluate one career record against one requirement."""
    record_id = record.get("record_id")

    if not isinstance(record_id, str) or not record_id:
        return None

    if record.get("privacy") == "restricted":
        return None

    categories = requirement.get("categories", [])

    if not isinstance(categories, list):
        categories = []

    if not _record_matches_category(record_type, categories):
        return None

    searchable_text = _record_text(record_type, record)

    if not searchable_text.strip():
        return None

    requirement_text = requirement.get("text", "")
    requirement_tokens = _tokens(requirement_text)
    record_tokens = _tokens(searchable_text)

    if not requirement_tokens:
        return None

    matched_tags = [
        tag
        for tag in requirement.get("skill_tags", [])
        if isinstance(tag, str) and _tag_matches(tag, searchable_text)
    ]

    matched_tokens = sorted(requirement_tokens.intersection(record_tokens))

    # A category match alone is not enough to establish relevance.
    if not matched_tags and not matched_tokens:
        return None

    tag_ratio = (
        len(matched_tags) / len(requirement.get("skill_tags", []))
        if requirement.get("skill_tags")
        else 0.0
    )

    token_ratio = len(matched_tokens) / len(requirement_tokens)

    category_match = any(
        record_type in CATEGORY_RECORD_TYPES.get(category, set()) for category in categories
    )

    score = tag_ratio * 55 + token_ratio * 35 + (10 if category_match else 0)

    score = round(min(score, 100), 1)

    verification_status = record.get(
        "verification_status",
        "unverified",
    )

    if verification_status not in {
        "unverified",
        "user_confirmed",
        "evidence_supported",
    }:
        verification_status = "unverified"

    evidence_ids = _get_record_evidence(
        record_id,
        record,
        evidence_records,
    )

    # Matching strength and factual verification are deliberately
    # separate. An unverified record cannot become a strong match.
    if score >= 65 and verification_status != "unverified":
        match_classification = "strong"
    elif score >= 30 and verification_status != "unverified":
        match_classification = "partial"
    else:
        match_classification = "potential"

    reasons = []

    if matched_tags:
        reasons.append("Matching skill tags: " + ", ".join(sorted(matched_tags)))

    if matched_tokens:
        reasons.append("Matching terms: " + ", ".join(matched_tokens))

    if category_match:
        reasons.append(f"Record type '{record_type}' is relevant to the requirement.")

    if verification_status == "unverified":
        reasons.append("The career record has not been verified.")

    if evidence_ids:
        reasons.append("Linked supporting evidence is available.")
    else:
        reasons.append("No linked supporting evidence was found.")

    return {
        "record_id": record_id,
        "record_type": record_type,
        "title": (
            record.get("title")
            or record.get("name")
            or record.get("job_title")
            or record.get("credential")
            or record.get("role")
            or record.get("organization")
            or record_id
        ),
        "match_score": score,
        "match_classification": match_classification,
        "verification_status": verification_status,
        "privacy": record.get("privacy", "private"),
        "matched_tags": sorted(matched_tags),
        "matched_terms": matched_tokens,
        "evidence_ids": evidence_ids,
        "reasons": reasons,
    }


def _validate_analysis(analysis: Any, job_id: str) -> None:
    """Ensure the job analysis has passed its review gate."""
    if not isinstance(analysis, dict):
        raise MatchingError("Job analysis must be a YAML mapping.")

    if analysis.get("job_id") != job_id:
        raise MatchingError("The job analysis ID does not match the requested job.")

    if analysis.get("analysis_version") != 3:
        raise MatchingError("Unsupported job analysis version. Expected analysis version 3.")

    if analysis.get("analysis_status") != "reviewed":
        raise MatchingError(
            "Job analysis has not been approved. "
            "Set analysis_status to 'reviewed' after reviewing it."
        )

    requirements = analysis.get("requirements")

    if not isinstance(requirements, list):
        raise MatchingError("Job analysis requirements must be a list.")

    requirement_ids: set[str] = set()

    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise MatchingError("Every requirement must be a YAML mapping.")

        requirement_id = requirement.get("requirement_id")

        if not isinstance(requirement_id, str) or not requirement_id:
            raise MatchingError("Every requirement must have a valid requirement_id.")

        if requirement_id in requirement_ids:
            raise MatchingError(f"Duplicate requirement ID: {requirement_id}")

        requirement_ids.add(requirement_id)

        if requirement.get("review_status") != "reviewed":
            raise MatchingError(f"{requirement_id} has not been reviewed.")

        if requirement.get("classification_conflict") is True:
            raise MatchingError(f"{requirement_id} has an unresolved classification conflict.")

        if requirement.get("classification") not in {
            "required",
            "preferred",
            "inferred",
        }:
            raise MatchingError(f"{requirement_id} has an invalid classification.")

        if not isinstance(requirement.get("text"), str):
            raise MatchingError(f"{requirement_id} has no valid requirement text.")

        for field in ("categories", "skill_tags"):
            if not isinstance(requirement.get(field, []), list):
                raise MatchingError(f"{requirement_id} has an invalid {field} field.")


def match_job(
    project_root: Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Match a reviewed job analysis against the career database."""
    analysis_path = project_root / "job-postings" / "analyzed" / f"{job_id}.yaml"

    if not analysis_path.is_file():
        raise MatchingError(f"Analyzed job posting not found: {job_id}")

    try:
        analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise MatchingError(f"Unable to read job analysis: {error}") from error

    _validate_analysis(analysis, job_id)

    try:
        records = load_records(project_root)
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise MatchingError(f"Unable to load career records: {error}") from error

    evidence_records = [item for item in records if item[0] == "evidence"]

    results = []

    for requirement in analysis["requirements"]:
        matches = []

        for record_type, _, record in records:
            if record_type == "evidence":
                continue

            result = _evaluate_record(
                requirement,
                record_type,
                record,
                evidence_records,
            )

            if result is not None:
                matches.append(result)

        matches.sort(
            key=lambda item: (
                item["match_score"],
                item["verification_status"] != "unverified",
                item["record_id"],
            ),
            reverse=True,
        )

        matches = matches[:10]

        if not matches:
            overall_classification = "insufficient"
            assessment = "no_supporting_records_found"
        elif any(match["match_classification"] == "strong" for match in matches):
            overall_classification = "strong"
            assessment = "supporting_records_found"
        elif any(match["match_classification"] == "partial" for match in matches):
            overall_classification = "partial"
            assessment = "supporting_records_found"
        else:
            overall_classification = "potential"
            assessment = "requires_human_review"

        results.append(
            {
                "requirement_id": requirement["requirement_id"],
                "requirement_text": requirement["text"],
                "classification": requirement["classification"],
                "category": requirement.get("category", "other"),
                "categories": requirement.get("categories", []),
                "skill_tags": requirement.get("skill_tags", []),
                "match_classification": overall_classification,
                "assessment": assessment,
                "match_count": len(matches),
                "matches": matches,
                "user_decision": "pending",
                "user_notes": "",
            }
        )

    summary = {
        "total": len(results),
        "strong": sum(item["match_classification"] == "strong" for item in results),
        "partial": sum(item["match_classification"] == "partial" for item in results),
        "potential": sum(item["match_classification"] == "potential" for item in results),
        "insufficient": sum(item["match_classification"] == "insufficient" for item in results),
    }

    report = {
        "report_version": 1,
        "job_id": job_id,
        "created_at": datetime.now(UTC).isoformat(),
        "matching_method": "deterministic_rules",
        "source_analysis_version": analysis["analysis_version"],
        "source_analysis_status": analysis["analysis_status"],
        "posting": analysis.get("posting", {}),
        "matching_policy": {
            "restricted_records_excluded": True,
            "unverified_records_limited_to_potential": True,
            "missing_records_are_not_confirmed_gaps": True,
            "master_records_modified": False,
            "maximum_matches_per_requirement": 10,
        },
        "summary": summary,
        "requirements": results,
        "review_status": "needs_user_review",
    }

    report_directory = project_root / "job-postings" / "matches"
    report_directory.mkdir(parents=True, exist_ok=True)

    report_path = report_directory / f"{job_id}.yaml"

    if report_path.exists() and not overwrite:
        raise MatchingError(
            f"Match report already exists: {report_path}. Use --overwrite to replace it."
        )

    report_path.write_text(
        yaml.safe_dump(
            report,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    return report


def load_match_report(
    project_root: Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a previously generated matching report."""
    report_path = project_root / "job-postings" / "matches" / f"{job_id}.yaml"

    if not report_path.is_file():
        raise MatchingError(f"Match report not found: {job_id}")

    try:
        report = yaml.safe_load(report_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise MatchingError(f"Unable to read match report: {error}") from error

    if not isinstance(report, dict):
        raise MatchingError("Match report must be a YAML mapping.")

    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeforge-matching",
        description="Match reviewed job requirements to career records.",
    )

    parser.add_argument(
        "--root",
        type=Path,
        help="ResumeForge project directory.",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    match_command = commands.add_parser(
        "match",
        help="Match a reviewed job posting.",
    )
    match_command.add_argument("job_id")
    match_command.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing match report.",
    )

    show_command = commands.add_parser(
        "show",
        help="Display a matching report.",
    )
    show_command.add_argument("job_id")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    root = args.root.expanduser().resolve() if args.root else Path.cwd().resolve()

    try:
        if args.command == "match":
            report = match_job(
                root,
                args.job_id,
                overwrite=args.overwrite,
            )

            summary = report["summary"]

            print("Matching report created.")
            print(f"Requirements: {summary['total']}")
            print(f"Strong: {summary['strong']}")
            print(f"Partial: {summary['partial']}")
            print(f"Potential: {summary['potential']}")
            print(f"Insufficient: {summary['insufficient']}")
            print(f"Report: job-postings/matches/{args.job_id}.yaml")
            return 0

        if args.command == "show":
            report = load_match_report(root, args.job_id)

            print(
                yaml.safe_dump(
                    report,
                    sort_keys=False,
                    allow_unicode=True,
                )
            )
            return 0

    except (MatchingError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    parser.error("Unknown command.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

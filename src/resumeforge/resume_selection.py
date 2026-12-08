"""Approved-content selection workflow for ResumeForge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from resumeforge.record_store import load_records
from resumeforge.resume_errors import ResumeGenerationError
from resumeforge.resume_io import (
    _load_yaml,
    _now,
    _project_root,
    _write_yaml,
)

SELECTION_VERSION = 1

RECORD_TYPES = {
    "employment",
    "achievement",
    "education",
    "certification",
    "skill",
    "project",
    "volunteer",
}

DECISIONS = {"pending", "include", "exclude"}


def _selection_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "selections" / f"{job_id}.yaml"


def _match_report_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "matches" / f"{job_id}.yaml"


def _record_title(record_type: str, record: dict[str, Any]) -> str:
    """Return a concise display title without changing the source record."""

    if record_type == "employment":
        title = record.get("job_title", "Untitled position")
        employer = record.get("employer")
        return f"{title} — {employer}" if employer else str(title)

    if record_type == "education":
        credential = record.get("credential", "Education")
        institution = record.get("institution")
        return f"{credential} — {institution}" if institution else str(credential)

    if record_type == "volunteer":
        role = record.get("role", "Volunteer")
        organization = record.get("organization")
        return f"{role} — {organization}" if organization else str(role)

    for field in ("title", "name"):
        value = record.get(field)
        if value:
            return str(value)

    return f"Untitled {record_type} record"


def _load_career_records(root: Path) -> dict[str, dict[str, Any]]:
    """Load eligible career records, excluding evidence and restricted data."""

    records: dict[str, dict[str, Any]] = {}

    try:
        stored_records = load_records(root)
    except (OSError, ValueError) as exc:
        raise ResumeGenerationError(f"Could not load career records: {exc}") from exc

    for record_type, path, record in stored_records:
        if record_type not in RECORD_TYPES:
            continue

        record_id = record.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            continue

        privacy = record.get("privacy", "private")
        if privacy == "restricted":
            continue

        records[record_id] = {
            "record_id": record_id,
            "record_type": record_type,
            "title": _record_title(record_type, record),
            "verification_status": record.get(
                "verification_status",
                "unverified",
            ),
            "privacy": privacy,
            "path": path,
            "record": record,
        }

    return records


def _matching_information(
    report: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Index matching information by career record ID."""

    information: dict[str, dict[str, Any]] = {}

    requirements = report.get("requirements", [])
    if not isinstance(requirements, list):
        raise ResumeGenerationError("Match report requirements must be a list.")

    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue

        requirement_id = requirement.get("requirement_id")
        requirement_classification = requirement.get("match_classification") or requirement.get(
            "classification"
        )

        matches = requirement.get("matches", [])
        if not isinstance(matches, list):
            continue

        for match in matches:
            if not isinstance(match, dict):
                continue

            record_id = match.get("record_id")
            if not isinstance(record_id, str):
                continue

            item = information.setdefault(
                record_id,
                {
                    "matched_requirement_ids": [],
                    "match_classifications": [],
                    "match_scores": [],
                },
            )

            if requirement_id and requirement_id not in item["matched_requirement_ids"]:
                item["matched_requirement_ids"].append(requirement_id)

            classification = (
                match.get("match_classification")
                or match.get("classification")
                or requirement_classification
            )

            if classification and classification not in item["match_classifications"]:
                item["match_classifications"].append(classification)

            score = match.get("match_score", match.get("score"))
            if isinstance(score, (int, float)):
                item["match_scores"].append(score)

    return information


def create_selection_draft(
    root: str | Path | None,
    job_id: str,
    overwrite: bool = False,
) -> Path:
    """Create a user-editable selection draft for a job."""

    project_root = _project_root(root)
    report_path = _match_report_path(project_root, job_id)
    report = _load_yaml(report_path)

    if report.get("job_id") != job_id:
        raise ResumeGenerationError("The match report job_id does not match the requested job.")

    if not isinstance(report.get("requirements"), list):
        raise ResumeGenerationError("Match report has no valid requirements list.")

    career_records = _load_career_records(project_root)
    matching_info = _matching_information(report)

    selection_records = []

    for record_id, item in sorted(career_records.items()):
        match_info = matching_info.get(
            record_id,
            {
                "matched_requirement_ids": [],
                "match_classifications": [],
                "match_scores": [],
            },
        )

        selection_records.append(
            {
                "record_id": record_id,
                "record_type": item["record_type"],
                "title": item["title"],
                "verification_status": item["verification_status"],
                "privacy": item["privacy"],
                "decision": "pending",
                "matched_requirement_ids": match_info["matched_requirement_ids"],
                "match_classifications": match_info["match_classifications"],
                "match_scores": match_info["match_scores"],
                "user_notes": "",
            }
        )

    posting = report.get("posting", {})
    if not isinstance(posting, dict):
        posting = {}

    selection = {
        "selection_version": SELECTION_VERSION,
        "job_id": job_id,
        "created_at": _now(),
        "status": "draft",
        "match_report_reviewed": False,
        "posting": {
            "title": posting.get("title", ""),
            "company": posting.get("company", ""),
        },
        "source_match_report": str(report_path.relative_to(project_root)),
        "records": selection_records,
        "instructions": (
            "Review the Phase 4 match report and set "
            "match_report_reviewed to true. Review every career record "
            "and set its decision to include or exclude. When finished, "
            "set status to approved. Do not edit master career records "
            "from this file."
        ),
    }

    path = _selection_path(project_root, job_id)
    _write_yaml(path, selection, overwrite=overwrite)
    return path


def load_selection(root: Path, job_id: str) -> dict[str, Any]:
    """Load a selection file and verify its job ID."""

    path = _selection_path(root, job_id)

    if not path.is_file():
        raise ResumeGenerationError(f"Selection file not found for job: {job_id}")

    selection = _load_yaml(path)

    if not isinstance(selection, dict):
        raise ResumeGenerationError(f"Invalid selection document for job: {job_id}")

    stored_job_id = selection.get("job_id")

    if stored_job_id != job_id:
        raise ResumeGenerationError(
            f"Selection job_id mismatch: expected '{job_id}', found '{stored_job_id}'."
        )

    return selection


def _approved_records(
    root: Path,
    selection: dict[str, Any],
) -> list[dict[str, Any]]:
    """Validate approval and resolve selected IDs against current records."""

    if selection.get("status") != "approved":
        raise ResumeGenerationError(
            "Selection is not approved. Review the selection YAML and set "
            "status: approved when finished."
        )

    if selection.get("match_report_reviewed") is not True:
        raise ResumeGenerationError(
            "The Phase 4 match report has not been marked as reviewed. "
            "Review the match report, then set match_report_reviewed: true."
        )

    career_records = _load_career_records(root)
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    selection_records = selection.get("records")
    if not isinstance(selection_records, list):
        raise ResumeGenerationError("Selection records must be a list.")

    for item in selection_records:
        if not isinstance(item, dict):
            raise ResumeGenerationError("Each selection record must be a mapping.")

        record_id = item.get("record_id")
        decision = item.get("decision")

        if not isinstance(record_id, str) or not record_id:
            raise ResumeGenerationError("A selection record has no record_id.")

        if record_id in seen_ids:
            raise ResumeGenerationError(f"Duplicate record in selection: {record_id}")
        seen_ids.add(record_id)

        if decision not in DECISIONS:
            raise ResumeGenerationError(f"Invalid decision for {record_id}: {decision!r}")

        if decision == "pending":
            raise ResumeGenerationError(f"Record {record_id} still has a pending decision.")

        if decision == "exclude":
            continue

        if record_id not in career_records:
            raise ResumeGenerationError(f"Selected career record no longer exists: {record_id}")

        current = career_records[record_id]

        if item.get("record_type") != current["record_type"]:
            raise ResumeGenerationError(
                f"Record type changed for {record_id}; recreate the selection."
            )

        selected.append(
            {
                **current,
                "matched_requirement_ids": item.get(
                    "matched_requirement_ids",
                    [],
                ),
                "match_classifications": item.get(
                    "match_classifications",
                    [],
                ),
                "user_notes": item.get("user_notes", ""),
            }
        )

    if not selected:
        raise ResumeGenerationError("No career records have been approved for inclusion.")

    return selected


def _require_verified_skills(records: list[dict[str, Any]]) -> None:
    """Block generation when an included skill is still unverified."""
    for item in records:
        if (
            item.get("record_type") == "skill"
            and item.get("record", {}).get("verification_status", "unverified") == "unverified"
        ):
            record_id = item.get("record_id", "unknown skill")
            raise ResumeGenerationError(
                f"Skill {record_id} is unverified. Verify it in Career Library at "
                f"/career/{record_id}, or exclude it from this resume."
            )

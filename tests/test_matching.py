from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from resumeforge.matching import MatchingError, match_job
from resumeforge.record_store import record_directory

JOB_ID = "test-systems-administrator"


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def _requirement(
    requirement_id: str,
    text: str,
    *,
    classification: str = "required",
    categories: list[str] | None = None,
    skill_tags: list[str] | None = None,
    review_status: str = "reviewed",
    classification_conflict: bool = False,
) -> dict[str, Any]:
    return {
        "requirement_id": requirement_id,
        "text": text,
        "classification": classification,
        "category": (categories or ["technical_skill"])[0],
        "categories": categories or ["technical_skill"],
        "skill_tags": skill_tags or [],
        "review_status": review_status,
        "classification_conflict": classification_conflict,
        "source_section": "Required qualifications",
        "user_notes": "",
    }


def _write_analysis(
    root: Path,
    requirements: list[dict[str, Any]] | None = None,
    *,
    analysis_status: str = "reviewed",
) -> Path:
    analysis_path = root / "job-postings" / "analyzed" / f"{JOB_ID}.yaml"

    analysis = {
        "analysis_version": 3,
        "job_id": JOB_ID,
        "analysis_status": analysis_status,
        "posting": {
            "title": "IT Systems Administrator",
            "company": "Example Company",
            "location": "Remote",
            "url": "",
            "source_sha256": "synthetic-test-data",
        },
        "requirement_count": len(requirements or []),
        "requirements": requirements or [],
    }

    _write_yaml(analysis_path, analysis)
    return analysis_path


def _write_record(
    root: Path,
    record_type: str,
    record: dict[str, Any],
) -> Path:
    directory = record_directory(root, record_type)
    path = directory / f"{record['record_id']}.yaml"
    _write_yaml(path, record)
    return path


def _skill_record(
    record_id: str = "SKL-001",
    *,
    name: str = "Windows Server administration",
    category: str = "technical",
    proficiency: str = "advanced",
    verification_status: str = "user_confirmed",
    privacy: str = "private",
    evidence_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "record_id": record_id,
        "name": name,
        "category": category,
        "proficiency": proficiency,
        "years_experience": 5,
        "last_used": "2026-01",
        "evidence_ids": evidence_ids or [],
        "verification_status": verification_status,
        "privacy": privacy,
        "notes": "",
    }


def _evidence_record(
    record_id: str = "EVD-001",
    *,
    supports_record_ids: list[str] | None = None,
    privacy: str = "private",
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "record_id": record_id,
        "title": "Synthetic lab validation record",
        "evidence_type": "document",
        "source_date": "2026-01-15",
        "file_reference": "",
        "source_reference": "",
        "supports_record_ids": supports_record_ids or [],
        "verification_status": "evidence_supported",
        "privacy": privacy,
        "notes": "Synthetic test evidence only.",
    }


def _load_report(root: Path) -> dict[str, Any]:
    report_path = root / "job-postings" / "matches" / f"{JOB_ID}.yaml"
    return yaml.safe_load(report_path.read_text(encoding="utf-8"))


def _run_match(root: Path) -> dict[str, Any]:
    match_job(root, JOB_ID)
    return _load_report(root)


def test_matching_requires_reviewed_analysis(tmp_path: Path) -> None:
    _write_analysis(
        tmp_path,
        [_requirement("REQ-001", "Windows Server administration")],
        analysis_status="draft_needs_review",
    )

    with pytest.raises(MatchingError):
        match_job(tmp_path, JOB_ID)


def test_matching_requires_each_requirement_to_be_reviewed(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                review_status="needs_review",
            )
        ],
    )

    with pytest.raises(MatchingError):
        match_job(tmp_path, JOB_ID)


def test_matching_rejects_classification_conflicts(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                classification_conflict=True,
            )
        ],
    )

    with pytest.raises(MatchingError):
        match_job(tmp_path, JOB_ID)


def test_matching_evaluates_required_and_preferred_requirements(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                classification="required",
                skill_tags=["windows_server", "windows"],
            ),
            _requirement(
                "REQ-002",
                "Linux administration",
                classification="preferred",
                skill_tags=["linux"],
            ),
        ],
    )

    _write_record(
        tmp_path,
        "skill",
        _skill_record(
            name="Windows Server administration",
            evidence_ids=["EVD-001"],
        ),
    )
    _write_record(
        tmp_path,
        "evidence",
        _evidence_record(supports_record_ids=["SKL-001"]),
    )

    report = _run_match(tmp_path)
    requirements = {item["requirement_id"]: item for item in report["requirements"]}

    assert set(requirements) == {"REQ-001", "REQ-002"}
    assert requirements["REQ-001"]["classification"] == "required"
    assert requirements["REQ-002"]["classification"] == "preferred"

    assert requirements["REQ-001"]["match_count"] >= 1
    assert requirements["REQ-001"]["match_classification"] in {
        "strong",
        "partial",
    }
    assert requirements["REQ-002"]["match_classification"] == "insufficient"


def test_skill_tags_can_support_a_match(tmp_path: Path) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    _write_record(
        tmp_path,
        "skill",
        _skill_record(name="Windows Server administration"),
    )

    report = _run_match(tmp_path)
    requirement = report["requirements"][0]

    assert requirement["match_count"] == 1
    assert requirement["matches"][0]["record_id"] == "SKL-001"
    assert requirement["matches"][0]["matched_tags"]


def test_evidence_is_associated_with_matching_records(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    _write_record(
        tmp_path,
        "skill",
        _skill_record(
            evidence_ids=["EVD-001"],
        ),
    )
    _write_record(
        tmp_path,
        "evidence",
        _evidence_record(supports_record_ids=["SKL-001"]),
    )

    report = _run_match(tmp_path)
    match = report["requirements"][0]["matches"][0]

    assert "EVD-001" in match["evidence_ids"]


def test_restricted_career_records_are_excluded(tmp_path: Path) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    _write_record(
        tmp_path,
        "skill",
        _skill_record(privacy="restricted"),
    )

    report = _run_match(tmp_path)
    requirement = report["requirements"][0]

    assert requirement["match_count"] == 0
    assert requirement["match_classification"] == "insufficient"


def test_unverified_records_are_limited_to_potential(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    _write_record(
        tmp_path,
        "skill",
        _skill_record(verification_status="unverified"),
    )

    report = _run_match(tmp_path)
    requirement = report["requirements"][0]

    assert requirement["match_count"] == 1
    assert requirement["match_classification"] == "potential"
    assert requirement["matches"][0]["verification_status"] == "unverified"


def test_missing_records_are_not_reported_as_confirmed_gaps(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Linux administration",
                skill_tags=["linux"],
            )
        ],
    )

    report = _run_match(tmp_path)
    requirement = report["requirements"][0]

    assert requirement["match_classification"] == "insufficient"
    assert requirement["assessment"] == "no_supporting_records_found"
    assert "confirmed_gap" not in requirement["assessment"]


def test_matching_does_not_modify_master_career_records(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    record_path = _write_record(
        tmp_path,
        "skill",
        _skill_record(),
    )
    original_bytes = record_path.read_bytes()

    _run_match(tmp_path)

    assert record_path.read_bytes() == original_bytes


def test_existing_report_is_not_overwritten_without_permission(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [_requirement("REQ-001", "Windows Server administration")],
    )

    first_report = _run_match(tmp_path)
    report_path = tmp_path / "job-postings" / "matches" / f"{JOB_ID}.yaml"
    original_bytes = report_path.read_bytes()

    with pytest.raises(MatchingError):
        match_job(tmp_path, JOB_ID)

    assert report_path.read_bytes() == original_bytes
    assert first_report["job_id"] == JOB_ID


def test_matching_can_explicitly_overwrite_existing_report(
    tmp_path: Path,
) -> None:
    _write_analysis(
        tmp_path,
        [_requirement("REQ-001", "Windows Server administration")],
    )
    _run_match(tmp_path)

    match_job(tmp_path, JOB_ID, overwrite=True)
    report = _load_report(tmp_path)

    assert report["job_id"] == JOB_ID


def test_matching_decisions_are_repeatable(tmp_path: Path) -> None:
    _write_analysis(
        tmp_path,
        [
            _requirement(
                "REQ-001",
                "Windows Server administration",
                skill_tags=["windows_server", "windows"],
            )
        ],
    )
    _write_record(
        tmp_path,
        "skill",
        _skill_record(),
    )

    first_report = _run_match(tmp_path)
    second_report = match_job(tmp_path, JOB_ID, overwrite=True)

    first_decisions = {
        "summary": first_report["summary"],
        "requirements": first_report["requirements"],
    }
    second_decisions = {
        "summary": second_report["summary"],
        "requirements": second_report["requirements"],
    }

    assert first_decisions == second_decisions


def test_report_is_marked_for_user_review(tmp_path: Path) -> None:
    _write_analysis(
        tmp_path,
        [_requirement("REQ-001", "Windows Server administration")],
    )

    report = _run_match(tmp_path)

    assert report["review_status"] == "needs_user_review"
    assert report["requirements"][0]["user_decision"] == "pending"

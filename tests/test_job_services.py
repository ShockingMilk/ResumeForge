"""Tests for shared job posting and matching services."""

from pathlib import Path

import pytest

from resumeforge.cli import run_init
from resumeforge.job_postings import JobPostingError
from resumeforge.matching import MatchingError
from resumeforge.services.jobs import (
    analyze_job_posting,
    get_job_analysis,
    get_job_posting,
    import_job_posting,
    list_job_postings,
    validate_job_id,
)
from resumeforge.services.matching import (
    get_job_match_report,
    match_job_posting,
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Create an initialized workspace for service tests."""
    assert run_init(tmp_path) == 0
    return tmp_path


@pytest.fixture
def imported_job(workspace: Path) -> dict:
    """Import a sample job posting."""
    return import_job_posting(
        workspace,
        title="Systems Administrator",
        company="Example Organization",
        location="Remote",
        pasted_text=(
            "Requirements\n"
            "- Windows Server administration\n"
            "- Linux administration\n"
            "- Network troubleshooting\n"
        ),
    )


def test_validate_job_id_accepts_generated_format() -> None:
    job_id = "systems-administrator-0123abcd"

    assert validate_job_id(job_id) == job_id


@pytest.mark.parametrize(
    "job_id",
    [
        "",
        "../outside-0123abcd",
        "/tmp/outside-0123abcd",
        "Systems-Administrator-0123abcd",
        "systems-administrator-0123abc",
        "systems-administrator-0123abcd.yaml",
        "systems_administrator-0123abcd",
        "systems-administrator-0123abcd/other",
    ],
)
def test_validate_job_id_rejects_invalid_values(job_id: str) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        validate_job_id(job_id)


def test_import_job_posting_preserves_metadata(
    workspace: Path,
    imported_job: dict,
) -> None:
    assert imported_job["title"] == "Systems Administrator"
    assert imported_job["company"] == "Example Organization"
    assert imported_job["location"] == "Remote"
    assert imported_job["job_id"]

    source_directory = workspace / "job-postings" / "incoming" / imported_job["job_id"]

    assert (source_directory / "source.txt").is_file()
    assert (source_directory / "extracted.txt").is_file()
    assert (source_directory / "posting.yaml").is_file()


def test_list_job_postings_returns_imported_jobs(
    workspace: Path,
    imported_job: dict,
) -> None:
    postings = list_job_postings(workspace)

    assert len(postings) == 1
    assert postings[0]["job_id"] == imported_job["job_id"]


def test_get_job_posting_returns_matching_posting(
    workspace: Path,
    imported_job: dict,
) -> None:
    posting = get_job_posting(workspace, imported_job["job_id"])

    assert posting is not None
    assert posting["title"] == "Systems Administrator"


def test_get_job_posting_returns_none_for_unknown_id(
    workspace: Path,
) -> None:
    assert (
        get_job_posting(
            workspace,
            "unknown-job-0123abcd",
        )
        is None
    )


def test_get_job_posting_rejects_path_traversal(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        get_job_posting(workspace, "../outside-0123abcd")


def test_analyze_job_posting_creates_reviewable_draft(
    workspace: Path,
    imported_job: dict,
) -> None:
    analysis = analyze_job_posting(
        workspace,
        imported_job["job_id"],
    )

    assert analysis["job_id"] == imported_job["job_id"]
    assert analysis["analysis_status"] == "draft_needs_review"
    assert analysis["analysis_method"] == "deterministic_rules"


def test_get_job_analysis_returns_analysis(
    workspace: Path,
    imported_job: dict,
) -> None:
    analyze_job_posting(workspace, imported_job["job_id"])

    analysis = get_job_analysis(workspace, imported_job["job_id"])

    assert analysis["job_id"] == imported_job["job_id"]


def test_get_job_analysis_rejects_invalid_id(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        get_job_analysis(workspace, "../outside-0123abcd")


def test_get_job_analysis_rejects_missing_analysis(
    workspace: Path,
    imported_job: dict,
) -> None:
    with pytest.raises(FileNotFoundError):
        get_job_analysis(workspace, imported_job["job_id"])


def test_match_job_posting_rejects_invalid_id(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        match_job_posting(workspace, "../outside-0123abcd")


def test_match_job_posting_preserves_review_requirement(
    workspace: Path,
    imported_job: dict,
) -> None:
    analyze_job_posting(workspace, imported_job["job_id"])

    with pytest.raises(MatchingError):
        match_job_posting(workspace, imported_job["job_id"])


def test_get_job_match_report_rejects_invalid_id(
    workspace: Path,
) -> None:
    with pytest.raises(ValueError, match="Invalid job ID"):
        get_job_match_report(workspace, "../outside-0123abcd")


def test_get_job_match_report_rejects_missing_report(
    workspace: Path,
    imported_job: dict,
) -> None:
    with pytest.raises(MatchingError):
        get_job_match_report(workspace, imported_job["job_id"])


def test_import_job_posting_requires_source(
    workspace: Path,
) -> None:
    with pytest.raises(JobPostingError):
        import_job_posting(
            workspace,
            title="Missing Source",
        )

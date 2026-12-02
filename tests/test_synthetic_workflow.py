"""End-to-end integration test using fictional career data."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import yaml

from resumeforge.job_postings import analyze_posting, import_posting
from resumeforge.matching import match_job
from resumeforge.resume_generation import create_selection_draft, generate_resume
from resumeforge.validation import validate_workspace

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = REPOSITORY_ROOT / "tests" / "fixtures" / "synthetic_career"


def _copy_synthetic_workspace(destination: Path) -> None:
    """Create an isolated workspace containing only fictional records."""

    shutil.copytree(
        FIXTURE_ROOT / "data",
        destination / "data",
    )

    shutil.copytree(
        REPOSITORY_ROOT / "schemas",
        destination / "schemas",
    )

    shutil.copytree(
        REPOSITORY_ROOT / "config" / "resume_profiles",
        destination / "config" / "resume_profiles",
    )


def _file_hashes(directory: Path) -> dict[str, str]:
    """Capture file hashes to detect unintended source-data changes."""

    hashes = {}

    for path in sorted(directory.rglob("*")):
        if path.is_file():
            relative_path = str(path.relative_to(directory))
            hashes[relative_path] = hashlib.sha256(path.read_bytes()).hexdigest()

    return hashes


def _review_analysis(analysis_path: Path) -> None:
    """Simulate a user reviewing and approving extracted requirements."""

    analysis = yaml.safe_load(analysis_path.read_text(encoding="utf-8"))

    assert isinstance(analysis, dict)
    assert analysis["requirements"]

    for requirement in analysis["requirements"]:
        requirement["review_status"] = "reviewed"
        requirement["classification_conflict"] = False

    analysis["analysis_status"] = "reviewed"

    analysis_path.write_text(
        yaml.safe_dump(
            analysis,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def _approve_selection(selection_path: Path) -> None:
    """Simulate a user reviewing and approving the selection."""

    selection = yaml.safe_load(selection_path.read_text(encoding="utf-8"))

    assert isinstance(selection, dict)
    assert selection["records"]

    selection["match_report_reviewed"] = True

    for record in selection["records"]:
        record["decision"] = "include"

    selection["status"] = "approved"

    selection_path.write_text(
        yaml.safe_dump(
            selection,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def test_complete_synthetic_resume_workflow(tmp_path: Path) -> None:
    """Exercise import, analysis, matching, selection, and generation."""

    project_root = tmp_path / "synthetic-workspace"
    project_root.mkdir()

    _copy_synthetic_workspace(project_root)

    # Validate the synthetic career database before using it.
    validation_issues = validate_workspace(project_root)

    assert validation_issues == []

    # Capture the original career data so we can verify immutability.
    original_hashes = _file_hashes(project_root / "data" / "career")

    # ---------------------------------------------------------
    # Step 1: Import a fictional job posting.
    # ---------------------------------------------------------

    posting_text = (FIXTURE_ROOT / "job-posting.txt").read_text(encoding="utf-8")

    posting = import_posting(
        project_root,
        title="Systems Administrator",
        company="Northstar Technical Services",
        location="Remote",
        pasted_text=posting_text,
    )

    job_id = posting["job_id"]

    assert job_id
    assert (project_root / "job-postings" / "incoming" / job_id / "extracted.txt").is_file()

    # ---------------------------------------------------------
    # Step 2: Analyze the imported posting.
    # ---------------------------------------------------------

    analysis = analyze_posting(
        project_root,
        job_id,
    )

    assert analysis["requirement_count"] >= 5

    analysis_path = project_root / "job-postings" / "analyzed" / f"{job_id}.yaml"

    assert analysis_path.is_file()

    # Simulate human review of the extracted requirements.
    _review_analysis(analysis_path)

    # ---------------------------------------------------------
    # Step 3: Match requirements against career records.
    # ---------------------------------------------------------

    report = match_job(
        project_root,
        job_id,
    )

    assert report["job_id"] == job_id
    assert report["summary"]["total"] >= 5

    classifications = {
        requirement["match_classification"] for requirement in report["requirements"]
    }

    # Strong evidence should exist for core IT requirements.
    assert "strong" in classifications

    # Documentation-related requirements should have partial support.
    assert "partial" in classifications

    # Unverified cloud experience must remain a potential match.
    assert "potential" in classifications

    # Kubernetes has deliberately been omitted from the career records.
    assert "insufficient" in classifications

    # An unverified record must never become a strong or partial match.
    for requirement in report["requirements"]:
        for match in requirement["matches"]:
            if match["verification_status"] == "unverified":
                assert match["match_classification"] == "potential"

    # ---------------------------------------------------------
    # Step 4: Create and approve a resume selection.
    # ---------------------------------------------------------

    selection_path = create_selection_draft(
        project_root,
        job_id,
    )

    assert selection_path.is_file()

    _approve_selection(selection_path)

    # ---------------------------------------------------------
    # Step 5: Generate all supported resume formats.
    # ---------------------------------------------------------

    resume_path, manifest_path = generate_resume(
        project_root,
        job_id,
        profile_id="technical",
        output_formats=("markdown", "docx", "pdf"),
    )

    assert resume_path.is_file()
    assert manifest_path.is_file()

    output_directory = project_root / "output" / "resumes" / job_id

    expected_outputs = (
        output_directory / "resume.md",
        output_directory / "resume.docx",
        output_directory / "resume.pdf",
    )

    for output_path in expected_outputs:
        assert output_path.is_file()
        assert output_path.stat().st_size > 0

    generated_markdown = resume_path.read_text(encoding="utf-8")

    assert "Alex Example" in generated_markdown
    assert "Windows Server" in generated_markdown
    assert "PowerShell" in generated_markdown

    # ---------------------------------------------------------
    # Step 6: Verify the generation manifest.
    # ---------------------------------------------------------

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["job_id"] == job_id
    assert set(manifest["formats"]) == {"markdown", "docx", "pdf"}
    assert len(manifest["generated_files"]) == 3

    # ---------------------------------------------------------
    # Step 7: Verify master career records were not modified.
    # ---------------------------------------------------------

    final_hashes = _file_hashes(project_root / "data" / "career")

    assert final_hashes == original_hashes

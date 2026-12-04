from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from resumeforge.record_store import load_records, save_record
from resumeforge.resume_generation import (
    ResumeGenerationError,
    create_selection_draft,
    generate_resume,
    load_selection,
)

JOB_ID = "sample-systems-administrator"


def _write_yaml(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(document, sort_keys=False),
        encoding="utf-8",
    )


def _copy_profiles(root: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]
    source = project_root / "config" / "resume_profiles"

    shutil.copytree(
        source,
        root / "config" / "resume_profiles",
        dirs_exist_ok=True,
    )


def _copy_schemas(root: Path) -> None:
    """Copy repository schemas into an isolated test workspace."""
    project_root = Path(__file__).resolve().parents[1]
    source = project_root / "schemas"
    destination = root / "schemas"

    if not source.is_dir():
        raise FileNotFoundError(f"Repository schemas directory not found: {source}")

    shutil.copytree(
        source,
        destination,
        dirs_exist_ok=True,
    )


def _create_skill(
    root: Path,
    record_id: str = "SKL-001",
    name: str = "Windows Server",
    verification_status: str = "user_confirmed",
    privacy: str = "private",
) -> None:
    """Create a valid skill record in the test workspace."""
    root.mkdir(parents=True, exist_ok=True)
    _copy_schemas(root)

    record = {
        "schema_version": "1.0",
        "record_id": record_id,
        "name": name,
        "category": "technical",
        "proficiency": "advanced",
        "years_experience": 5,
        "last_used": "2026-01",
        "evidence_ids": [],
        "verification_status": verification_status,
        "privacy": privacy,
        "notes": "Test skill record.",
    }

    save_record(root, "skill", record)


def _create_report(root: Path) -> None:
    report = {
        "job_id": JOB_ID,
        "analysis_version": 3,
        "analysis_status": "reviewed",
        "matching_method": "deterministic",
        "created_at": "2026-12-01T12:00:00+00:00",
        "posting": {
            "title": "Systems Administrator",
            "company": "Example Organization",
        },
        "summary": {},
        "requirements": [
            {
                "requirement_id": "REQ-001",
                "requirement_text": "Windows Server administration",
                "classification": "required",
                "category": "technical_skill",
                "categories": ["technical_skill"],
                "skill_tags": ["windows_server"],
                "match_classification": "strong",
                "assessment": "supporting_records_found",
                "matches": [
                    {
                        "record_id": "SKL-001",
                        "record_type": "skill",
                        "title": "Windows Server",
                        "score": 90,
                        "verification_status": "user_confirmed",
                        "privacy": "private",
                        "matched_tags": ["windows_server"],
                        "matched_terms": ["windows", "server"],
                        "evidence_ids": [],
                        "reasons": [],
                    }
                ],
            }
        ],
        "review_status": "needs_user_review",
    }

    _write_yaml(
        root / "job-postings" / "matches" / f"{JOB_ID}.yaml",
        report,
    )


def _create_profile(root: Path) -> None:
    profile = {
        "schema_version": "1.0",
        "profile_id": "PROFILE-001",
        "display_name": "Alex Example",
        "professional_summary": ("IT specialist experienced in systems administration."),
        "contact": {
            "email": "alex@example.test",
            "phone": "555-0100",
            "location": "Example City",
        },
    }

    _write_yaml(
        root / "data" / "personal" / "profile.yaml",
        profile,
    )


def _workspace(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)

    _copy_schemas(root)
    _copy_profiles(root)

    _create_skill(root)
    _create_report(root)
    _create_profile(root)


def _selection_path(root: Path) -> Path:
    return root / "job-postings" / "selections" / f"{JOB_ID}.yaml"


def _approve_selection(root: Path) -> dict:
    selection_path = _selection_path(root)
    selection = yaml.safe_load(selection_path.read_text(encoding="utf-8"))

    selection["status"] = "approved"
    selection["match_report_reviewed"] = True

    for item in selection["records"]:
        item["decision"] = "include" if item["record_id"] == "SKL-001" else "exclude"

    _write_yaml(selection_path, selection)
    return selection


def _get_skill_record_path(root: Path, record_id: str) -> Path:
    for record_type, path, record in load_records(root):
        if record_type == "skill" and record.get("record_id") == record_id:
            return path

    raise AssertionError(f"Skill record not found: {record_id}")


def test_create_selection_draft_lists_career_records(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)

    path = create_selection_draft(tmp_path, JOB_ID)
    selection = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert selection["job_id"] == JOB_ID
    assert selection["status"] == "draft"
    assert selection["match_report_reviewed"] is False
    assert len(selection["records"]) == 1

    item = selection["records"][0]

    assert item["record_id"] == "SKL-001"
    assert item["decision"] == "pending"
    assert item["matched_requirement_ids"] == ["REQ-001"]
    assert item["match_classifications"] == ["strong"]


def test_selection_draft_refuses_overwrite_without_permission(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)

    with pytest.raises(
        ResumeGenerationError,
        match="Refusing to overwrite",
    ):
        create_selection_draft(tmp_path, JOB_ID)


def test_generation_requires_approved_selection(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)

    with pytest.raises(
        ResumeGenerationError,
        match="not approved",
    ):
        generate_resume(tmp_path, JOB_ID)


def test_generation_requires_match_report_review(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)

    selection = yaml.safe_load(_selection_path(tmp_path).read_text(encoding="utf-8"))
    selection["status"] = "approved"

    for item in selection["records"]:
        item["decision"] = "include"

    _write_yaml(_selection_path(tmp_path), selection)

    with pytest.raises(
        ResumeGenerationError,
        match="match report has not been marked as reviewed",
    ):
        generate_resume(tmp_path, JOB_ID)


def test_generation_rejects_pending_decisions(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)

    selection = yaml.safe_load(_selection_path(tmp_path).read_text(encoding="utf-8"))
    selection["status"] = "approved"
    selection["match_report_reviewed"] = True

    _write_yaml(_selection_path(tmp_path), selection)

    with pytest.raises(
        ResumeGenerationError,
        match="pending decision",
    ):
        generate_resume(tmp_path, JOB_ID)


def test_generation_creates_markdown_and_manifest(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
    )

    resume = resume_path.read_text(encoding="utf-8")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert "# Alex Example" in resume
    assert "alex@example.test" in resume
    assert "Professional Summary" in resume
    assert "## Skills" in resume
    assert "Windows Server" in resume
    assert "Systems Administrator" in resume

    assert manifest["job_id"] == JOB_ID
    assert manifest["format"] == "markdown"
    assert manifest["record_count"] == 1
    assert manifest["match_report_reviewed"] is True
    assert manifest["selected_records"][0]["record_id"] == "SKL-001"
    assert any(
        "Windows Server" in item
        for item in manifest["content_inventory"]
    )


def test_generation_does_not_modify_master_record(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)

    before_record = next(
        record
        for record_type, _path, record in load_records(tmp_path)
        if (record_type == "skill" and record.get("record_id") == "SKL-001")
    )

    before = yaml.safe_dump(before_record, sort_keys=True)

    generate_resume(tmp_path, JOB_ID)

    after_record = next(
        record
        for record_type, _path, record in load_records(tmp_path)
        if (record_type == "skill" and record.get("record_id") == "SKL-001")
    )

    after = yaml.safe_dump(after_record, sort_keys=True)

    assert after == before


def test_generation_refuses_overwrite_without_permission(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)
    generate_resume(tmp_path, JOB_ID)

    with pytest.raises(
        ResumeGenerationError,
        match="Output already exists",
    ):
        generate_resume(tmp_path, JOB_ID)


def test_generation_allows_explicit_overwrite(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)
    generate_resume(tmp_path, JOB_ID)

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        overwrite=True,
    )

    assert resume_path.is_file()
    assert manifest_path.is_file()


def test_restricted_records_are_not_offered_for_selection(
    tmp_path: Path,
) -> None:
    _create_skill(tmp_path)
    _create_skill(
        tmp_path,
        record_id="SKL-002",
        name="Restricted Skill",
        privacy="restricted",
    )
    _create_report(tmp_path)

    path = create_selection_draft(tmp_path, JOB_ID)
    selection = yaml.safe_load(path.read_text(encoding="utf-8"))

    record_ids = {item["record_id"] for item in selection["records"]}

    assert "SKL-001" in record_ids
    assert "SKL-002" not in record_ids


def test_unverified_selected_records_are_flagged_in_manifest(
    tmp_path: Path,
) -> None:
    _copy_profiles(tmp_path)
    _create_skill(
        tmp_path,
        verification_status="unverified",
    )

    record_path = _get_skill_record_path(
        tmp_path,
        "SKL-001",
    )
    record_path.unlink()

    record = {
        "schema_version": "1.0",
        "record_id": "SKL-001",
        "name": "Windows Server",
        "category": "technical",
        "proficiency": "advanced",
        "years_experience": 5,
        "last_used": "2026-01",
        "evidence_ids": [],
        "verification_status": "unverified",
        "privacy": "private",
        "notes": "",
    }
    save_record(tmp_path, "skill", record)

    _create_report(tmp_path)
    _create_profile(tmp_path)

    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)

    _resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
    )
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["warnings"]
    assert "SKL-001" in manifest["warnings"][0]


def test_load_selection_checks_job_id(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)

    wrong_selection = {
        "selection_version": 1,
        "job_id": "another-job",
        "status": "draft",
        "records": [],
    }

    _write_yaml(
        tmp_path / "job-postings" / "selections" / f"{JOB_ID}.yaml",
        wrong_selection,
    )

    with pytest.raises(
        ResumeGenerationError,
        match="job_id",
    ):
        load_selection(tmp_path, JOB_ID)


def test_generation_records_selected_profile(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)

    _resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        profile_id="technical",
    )

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["resume_profile"]["profile_id"] == "technical"
    assert manifest["resume_profile"]["name"] == "Technical"
    assert manifest["resume_profile"]["version"] == "1.0"


def test_generation_rejects_unknown_profile(
    tmp_path: Path,
) -> None:
    _workspace(tmp_path)
    create_selection_draft(tmp_path, JOB_ID)
    _approve_selection(tmp_path)

    with pytest.raises(
        ResumeGenerationError,
        match="was not found",
    ):
        generate_resume(
            tmp_path,
            JOB_ID,
            profile_id="academic",
        )


# ---------------------------------------------------------------------------
# Phase 5C: End-to-end document format integration tests
# ---------------------------------------------------------------------------


def _prepare_approved_workspace(root: Path) -> None:
    """Create a workspace with an approved selection ready for generation."""

    _workspace(root)
    create_selection_draft(root, JOB_ID)
    _approve_selection(root)


@pytest.mark.parametrize(
    ("output_format", "extension"),
    [
        ("markdown", ".md"),
        ("docx", ".docx"),
        ("pdf", ".pdf"),
    ],
)
def test_generation_creates_requested_single_format(
    tmp_path: Path,
    output_format: str,
    extension: str,
) -> None:
    """Generate each supported format independently."""

    if output_format == "docx":
        pytest.importorskip("docx")

    if output_format == "pdf":
        pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=(output_format,),
    )

    assert resume_path.is_file()
    assert resume_path.suffix == extension
    assert manifest_path.is_file()
    assert resume_path.stat().st_size > 0

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["formats"] == [output_format]
    assert manifest["format"] == output_format
    assert manifest["output_file"] == str(resume_path.relative_to(tmp_path))

    assert manifest["generated_files"] == [
        {
            "format": output_format,
            "path": str(resume_path.relative_to(tmp_path)),
        }
    ]


def test_generation_creates_all_three_formats(
    tmp_path: Path,
) -> None:
    """Generate Markdown, DOCX, and PDF in one workflow."""

    pytest.importorskip("docx")
    pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=("markdown", "docx", "pdf"),
    )

    output_directory = tmp_path / "output" / "resumes" / JOB_ID

    expected_files = {
        "resume.md",
        "resume.docx",
        "resume.pdf",
    }

    actual_files = {
        path.name
        for path in output_directory.iterdir()
        if path.is_file() and path.name != "manifest.yaml"
    }

    assert actual_files == expected_files
    assert resume_path == output_directory / "resume.md"
    assert manifest_path == output_directory / "manifest.yaml"

    assert (output_directory / "resume.md").read_text(encoding="utf-8").startswith("# Alex Example")

    assert (output_directory / "resume.docx").read_bytes().startswith(b"PK")
    assert (output_directory / "resume.pdf").read_bytes().startswith(b"%PDF")


def test_multi_format_manifest_records_every_output(
    tmp_path: Path,
) -> None:
    """Verify that the manifest describes all generated formats."""

    pytest.importorskip("docx")
    pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    _resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=("markdown", "docx", "pdf"),
    )

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["format"] == "multiple"
    assert manifest["formats"] == ["markdown", "docx", "pdf"]

    generated_formats = {item["format"] for item in manifest["generated_files"]}

    assert generated_formats == {"markdown", "docx", "pdf"}
    assert len(manifest["generated_files"]) == 3

    for item in manifest["generated_files"]:
        output_path = tmp_path / item["path"]
        assert output_path.is_file()


def test_generation_defaults_to_markdown_for_compatibility(
    tmp_path: Path,
) -> None:
    """Existing callers without output_formats continue generating Markdown."""

    _prepare_approved_workspace(tmp_path)

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
    )

    assert resume_path.name == "resume.md"

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["format"] == "markdown"
    assert manifest["formats"] == ["markdown"]
    assert len(manifest["generated_files"]) == 1


def test_generation_rejects_unsupported_output_format(
    tmp_path: Path,
) -> None:
    """Unknown output formats are rejected before files are generated."""

    _prepare_approved_workspace(tmp_path)

    with pytest.raises(
        ResumeGenerationError,
        match="Unsupported resume format",
    ):
        generate_resume(
            tmp_path,
            JOB_ID,
            output_formats=("html",),
        )

    output_directory = tmp_path / "output" / "resumes" / JOB_ID
    assert not output_directory.exists()


def test_generation_rejects_empty_output_format_list(
    tmp_path: Path,
) -> None:
    """At least one output format must be requested."""

    _prepare_approved_workspace(tmp_path)

    with pytest.raises(
        ResumeGenerationError,
        match="At least one output format",
    ):
        generate_resume(
            tmp_path,
            JOB_ID,
            output_formats=(),
        )


def test_generation_refuses_multi_format_overwrite_without_permission(
    tmp_path: Path,
) -> None:
    """Existing files from a multi-format run cannot be silently replaced."""

    pytest.importorskip("docx")
    pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    formats = ("markdown", "docx", "pdf")

    generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=formats,
    )

    with pytest.raises(
        ResumeGenerationError,
        match="Output already exists",
    ):
        generate_resume(
            tmp_path,
            JOB_ID,
            output_formats=formats,
        )


def test_generation_allows_multi_format_overwrite_when_explicit(
    tmp_path: Path,
) -> None:
    """Explicit overwrite replaces all requested formats and the manifest."""

    pytest.importorskip("docx")
    pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    formats = ("markdown", "docx", "pdf")

    generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=formats,
    )

    resume_path, manifest_path = generate_resume(
        tmp_path,
        JOB_ID,
        overwrite=True,
        output_formats=formats,
    )

    output_directory = tmp_path / "output" / "resumes" / JOB_ID

    assert resume_path.is_file()
    assert manifest_path.is_file()
    assert (output_directory / "resume.md").is_file()
    assert (output_directory / "resume.docx").is_file()
    assert (output_directory / "resume.pdf").is_file()


def test_multi_format_generation_does_not_modify_master_records(
    tmp_path: Path,
) -> None:
    """Generating several formats leaves the master career database unchanged."""

    pytest.importorskip("docx")
    pytest.importorskip("reportlab")

    _prepare_approved_workspace(tmp_path)

    before_records = {
        (record_type, record.get("record_id")): yaml.safe_dump(
            record,
            sort_keys=True,
        )
        for record_type, _path, record in load_records(tmp_path)
    }

    generate_resume(
        tmp_path,
        JOB_ID,
        output_formats=("markdown", "docx", "pdf"),
    )

    after_records = {
        (record_type, record.get("record_id")): yaml.safe_dump(
            record,
            sort_keys=True,
        )
        for record_type, _path, record in load_records(tmp_path)
    }

    assert after_records == before_records


def test_generation_reports_optional_renderer_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Renderer dependency failures become clear generation errors."""

    pytest.importorskip("docx")

    import resumeforge.document_renderers as document_renderers

    _prepare_approved_workspace(tmp_path)

    def fail_docx(_document):
        raise document_renderers.DocumentRenderError(
            "DOCX output requires the optional document dependencies."
        )

    monkeypatch.setattr(
        document_renderers,
        "render_docx",
        fail_docx,
    )

    with pytest.raises(
        ResumeGenerationError,
        match="DOCX output requires",
    ):
        generate_resume(
            tmp_path,
            JOB_ID,
            output_formats=("docx",),
        )

    output_directory = tmp_path / "output" / "resumes" / JOB_ID

    assert not (output_directory / "resume.docx").exists()
    assert not (output_directory / "manifest.yaml").exists()

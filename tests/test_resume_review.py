"""Tests for generated resume integrity, quality, and human review."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml

from resumeforge.resume_review import (
    ResumeReviewError,
    record_human_review,
    review_generation,
)

JOB_ID = "TEST-001"


def _write_manifest(
    root: Path,
    manifest: dict,
    *,
    tailored: bool = False,
) -> Path:
    output_directory = root / "output" / "resumes" / JOB_ID
    output_directory.mkdir(parents=True, exist_ok=True)

    manifest_name = "tailoring-manifest.yaml" if tailored else "manifest.yaml"
    path = output_directory / manifest_name
    path.write_text(
        yaml.safe_dump(manifest, sort_keys=False),
        encoding="utf-8",
    )
    return path


def _workspace(
    tmp_path: Path,
    *,
    tailored: bool = False,
    artifact_path: str = "output/resumes/TEST-001/resume.md",
    content: str = "# Alex Morgan\n\n## Skills\n\n- Windows Server\n",
    content_inventory: list[str] | None = None,
    warnings: list[str] | None = None,
) -> Path:
    root = tmp_path
    output_directory = root / "output" / "resumes" / JOB_ID
    output_directory.mkdir(parents=True, exist_ok=True)

    artifact = root / artifact_path
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(content, encoding="utf-8")

    manifest = {
        "job_id": JOB_ID,
        "formats": ["markdown"],
        "generated_files": [
            {
                "format": "markdown",
                "path": artifact_path,
            }
        ],
        "content_inventory": content_inventory
        if content_inventory is not None
        else ["Alex Morgan", "Windows Server"],
        "warnings": warnings or [],
    }

    _write_manifest(root, manifest, tailored=tailored)
    return root


def _load_manifest(root: Path, *, tailored: bool = False) -> dict:
    name = "tailoring-manifest.yaml" if tailored else "manifest.yaml"
    path = root / "output" / "resumes" / JOB_ID / name
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_reviews_standard_generation_and_records_fingerprint(tmp_path: Path) -> None:
    root = _workspace(tmp_path)

    report_path, report = review_generation(root, JOB_ID)

    assert report_path.is_file()
    assert report["overall_status"] == "passed"
    assert report["quality_status"] == "passed"
    assert report["user_review_status"] == "pending"
    assert report["generation_type"] == "standard"
    assert report["artifact_count"] == 1

    artifact = report["artifacts"][0]
    assert artifact["format"] == "markdown"
    assert artifact["readable"] is True
    assert artifact["size_bytes"] > 0
    assert len(artifact["sha256"]) == 64
    assert artifact["validation_status"] == "passed"

    saved_report = yaml.safe_load(report_path.read_text(encoding="utf-8"))
    assert saved_report == report


def test_reviews_tailored_generation(tmp_path: Path) -> None:
    root = _workspace(tmp_path, tailored=True)

    report_path, report = review_generation(
        root,
        JOB_ID,
        tailored=True,
    )

    assert report_path.is_file()
    assert report["generation_type"] == "tailored"
    assert report["overall_status"] == "passed"


def test_review_rejects_missing_artifact(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    (root / "output/resumes/TEST-001/resume.md").unlink()

    with pytest.raises(ResumeReviewError, match="missing"):
        review_generation(root, JOB_ID)


def test_review_rejects_manifest_path_traversal(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        artifact_path="../outside.md",
    )

    with pytest.raises(ResumeReviewError, match="Unsafe manifest path"):
        review_generation(root, JOB_ID)


def test_review_rejects_manifest_format_mismatch(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    manifest = _load_manifest(root)
    manifest["formats"] = ["pdf"]
    _write_manifest(root, manifest)

    with pytest.raises(ResumeReviewError, match="do not match"):
        review_generation(root, JOB_ID)


def test_review_rejects_invalid_job_id(tmp_path: Path) -> None:
    with pytest.raises(ResumeReviewError, match="Invalid job ID"):
        review_generation(tmp_path, "../outside")


def test_review_rejects_wrong_manifest_job_id(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    manifest = _load_manifest(root)
    manifest["job_id"] = "OTHER-JOB"
    _write_manifest(root, manifest)

    with pytest.raises(ResumeReviewError, match="does not match"):
        review_generation(root, JOB_ID)


def test_review_report_does_not_modify_generated_resume(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    resume_path = root / "output/resumes/TEST-001/resume.md"
    original = resume_path.read_bytes()

    review_generation(root, JOB_ID)

    assert resume_path.read_bytes() == original


def test_review_warns_when_expected_content_is_missing(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        content_inventory=[
            "Alex Morgan",
            "Windows Server",
            "Advanced PowerShell automation",
        ],
    )

    _, report = review_generation(root, JOB_ID)

    check = next(
        item for item in report["checks"] if item["check_id"] == "expected_content_coverage"
    )

    assert check["status"] == "warning"
    assert check["missing_item_count"] == 1
    assert any("Advanced PowerShell" in item for item in report["warnings"])


def test_review_detects_repeated_substantial_content(tmp_path: Path) -> None:
    repeated = "Managed Windows Server environments for distributed teams."
    root = _workspace(
        tmp_path,
        content=f"# Alex Morgan\n\n{repeated}\n\n{repeated}\n",
    )

    _, report = review_generation(root, JOB_ID)

    check = next(item for item in report["checks"] if item["check_id"] == "duplicate_content")

    assert check["status"] == "warning"
    assert check["duplicate_count"] == 1


def test_review_carries_forward_generation_warnings(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        warnings=["SKL-001 is marked unverified."],
    )

    _, report = review_generation(root, JOB_ID)

    assert any("SKL-001" in warning for warning in report["warnings"])

    check = next(item for item in report["checks"] if item["check_id"] == "generation_warnings")
    assert check["status"] == "warning"


def test_review_detects_excluded_content_using_original_plan(
    tmp_path: Path,
) -> None:
    root = _workspace(
        tmp_path,
        tailored=True,
        content=("# Alex Morgan\n\nManaged legacy Solaris servers for a distributed team.\n"),
    )

    plan_path = root / "job-postings" / "tailoring" / f"{JOB_ID}.yaml"
    plan_path.parent.mkdir(parents=True, exist_ok=True)

    plan = {
        "job_id": JOB_ID,
        "items": [
            {
                "item_id": "EMP-001:responsibilities:000",
                "decision": "exclude",
                "original_text": ("Managed legacy Solaris servers for a distributed team."),
            }
        ],
    }

    plan_content = yaml.safe_dump(plan, sort_keys=False).encode("utf-8")
    plan_path.write_bytes(plan_content)

    manifest = _load_manifest(root, tailored=True)
    manifest["source_tailoring_file"] = str(plan_path.relative_to(root))
    manifest["source_tailoring_sha256"] = hashlib.sha256(plan_content).hexdigest()
    manifest["excluded_item_ids"] = ["EMP-001:responsibilities:000"]
    _write_manifest(root, manifest, tailored=True)

    _, report = review_generation(root, JOB_ID, tailored=True)

    check = next(item for item in report["checks"] if item["check_id"] == "excluded_content")

    assert check["status"] == "warning"
    assert check["possible_leak_count"] == 1
    assert any("Excluded content may appear" in item for item in report["warnings"])


def test_review_does_not_claim_excluded_check_when_plan_changed(
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path, tailored=True)

    plan_path = root / "job-postings" / "tailoring" / f"{JOB_ID}.yaml"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(
        yaml.safe_dump(
            {
                "job_id": JOB_ID,
                "items": [
                    {
                        "item_id": "EMP-001:description",
                        "decision": "exclude",
                        "original_text": "Managed legacy systems.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    original_hash = hashlib.sha256(plan_path.read_bytes()).hexdigest()

    manifest = _load_manifest(root, tailored=True)
    manifest["source_tailoring_file"] = str(plan_path.relative_to(root))
    manifest["source_tailoring_sha256"] = original_hash
    manifest["excluded_item_ids"] = ["EMP-001:description"]
    _write_manifest(root, manifest, tailored=True)

    plan_path.write_text("# Changed after generation\n", encoding="utf-8")

    _, report = review_generation(root, JOB_ID, tailored=True)

    check = next(item for item in report["checks"] if item["check_id"] == "excluded_content")

    assert check["status"] == "not_evaluated"
    assert any("changed after generation" in item for item in report["warnings"])


def test_review_detects_cross_format_text_difference(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    output_directory = root / "output" / "resumes" / JOB_ID
    second_path = output_directory / "resume-copy.md"
    second_path.write_text(
        "# Alex Morgan\n\n## Skills\n\n- Linux administration\n",
        encoding="utf-8",
    )

    manifest = _load_manifest(root)
    manifest["formats"] = ["markdown", "markdown"]
    manifest["generated_files"].append(
        {
            "format": "markdown",
            "path": str(second_path.relative_to(root)),
        }
    )
    _write_manifest(root, manifest)

    _, report = review_generation(root, JOB_ID)

    check = next(
        item for item in report["checks"] if item["check_id"] == "cross_format_consistency"
    )

    assert check["status"] == "warning"
    assert any("Extracted content differs" in item for item in report["warnings"])


def test_human_review_records_decision_and_reviewer(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review_generation(root, JOB_ID)

    report_path, report = record_human_review(
        root,
        JOB_ID,
        reviewer="Alex Morgan",
        decision="approved",
        notes="Reviewed content and formatting.",
    )

    assert report_path.is_file()
    assert report["user_review_status"] == "completed"
    assert report["human_review"]["status"] == "completed"
    assert report["human_review"]["decision"] == "approved"
    assert report["human_review"]["reviewer"] == "Alex Morgan"
    assert report["human_review"]["notes"] == "Reviewed content and formatting."


def test_human_review_rejects_stale_artifacts(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review_generation(root, JOB_ID)

    resume_path = root / "output" / "resumes" / JOB_ID / "resume.md"
    resume_path.write_text(
        resume_path.read_text(encoding="utf-8") + "\nUpdated after review.\n",
        encoding="utf-8",
    )

    with pytest.raises(ResumeReviewError, match="stale"):
        record_human_review(
            root,
            JOB_ID,
            reviewer="Alex Morgan",
            decision="approved",
        )


def test_rerunning_review_resets_stale_human_decision(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review_generation(root, JOB_ID)

    record_human_review(
        root,
        JOB_ID,
        reviewer="Alex Morgan",
        decision="approved",
    )

    resume_path = root / "output" / "resumes" / JOB_ID / "resume.md"
    resume_path.write_text(
        resume_path.read_text(encoding="utf-8") + "\nAdditional content.\n",
        encoding="utf-8",
    )

    _, report = review_generation(root, JOB_ID)

    assert report["user_review_status"] == "pending"
    assert report["human_review"]["status"] == "pending"
    assert any("previous human review is stale" in item for item in report["warnings"])


def test_rerunning_review_preserves_current_human_decision(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review_generation(root, JOB_ID)

    record_human_review(
        root,
        JOB_ID,
        reviewer="Alex Morgan",
        decision="approved",
    )

    _, report = review_generation(root, JOB_ID)

    assert report["user_review_status"] == "completed"
    assert report["human_review"]["decision"] == "approved"


def test_review_rejects_invalid_human_decision(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review_generation(root, JOB_ID)

    with pytest.raises(ResumeReviewError, match="Decision must be"):
        record_human_review(
            root,
            JOB_ID,
            reviewer="Alex Morgan",
            decision="maybe",
        )


def test_review_handles_markdown_docx_and_pdf_together(tmp_path: Path) -> None:
    pytest.importorskip("docx")
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdf")

    from resumeforge.document_renderers import render_document
    from resumeforge.resume_document import (
        Paragraph,
        ResumeDocument,
        ResumeSection,
        document_text_inventory,
    )

    document = ResumeDocument(
        title="Alex Morgan",
        contact=("alex@example.test",),
        sections=(
            ResumeSection(
                section_id="skills",
                title="Skills",
                blocks=(Paragraph("Windows Server administration"),),
            ),
        ),
    )

    output_directory = tmp_path / "output" / "resumes" / JOB_ID
    output_directory.mkdir(parents=True)

    formats = ("markdown", "docx", "pdf")
    generated_files = []

    for output_format, filename in (
        ("markdown", "resume.md"),
        ("docx", "resume.docx"),
        ("pdf", "resume.pdf"),
    ):
        output_path = output_directory / filename
        output_path.write_bytes(render_document(document, output_format))
        generated_files.append(
            {
                "format": output_format,
                "path": str(output_path.relative_to(tmp_path)),
            }
        )

    _write_manifest(
        tmp_path,
        {
            "job_id": JOB_ID,
            "formats": list(formats),
            "generated_files": generated_files,
            "content_inventory": document_text_inventory(document),
            "warnings": [],
        },
    )

    _, report = review_generation(tmp_path, JOB_ID)

    assert report["overall_status"] == "passed"
    assert report["artifact_count"] == 3
    assert all(item["readable"] for item in report["artifacts"])

    pdf_artifact = next(item for item in report["artifacts"] if item["format"] == "pdf")
    assert pdf_artifact["page_count"] >= 1

    consistency = next(
        item for item in report["checks"] if item["check_id"] == "cross_format_consistency"
    )
    print(consistency["comparisons"])
    assert consistency["status"] == "passed"

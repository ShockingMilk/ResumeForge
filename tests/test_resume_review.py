"""Tests for generated resume integrity review."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from resumeforge.resume_review import (
    ResumeReviewError,
    review_generation,
)


def _workspace(
    tmp_path: Path,
    *,
    tailored: bool = False,
    artifact_path: str = "output/resumes/TEST-001/resume.md",
) -> Path:
    root = tmp_path
    output_directory = root / "output" / "resumes" / "TEST-001"
    output_directory.mkdir(parents=True)

    content = b"# Alex Morgan\n\n## Skills\n\n- Windows Server\n"
    (root / artifact_path).parent.mkdir(parents=True, exist_ok=True)
    (root / artifact_path).write_bytes(content)

    manifest = {
        "job_id": "TEST-001",
        "formats": ["markdown"],
        "generated_files": [
            {
                "format": "markdown",
                "path": artifact_path,
            }
        ],
    }
    manifest_name = "tailoring-manifest.yaml" if tailored else "manifest.yaml"
    (output_directory / manifest_name).write_text(
        yaml.safe_dump(manifest, sort_keys=False),
        encoding="utf-8",
    )
    return root


def test_reviews_standard_generation_and_records_fingerprint(tmp_path: Path) -> None:
    root = _workspace(tmp_path)

    report_path, report = review_generation(root, "TEST-001")

    assert report_path.is_file()
    assert report["overall_status"] == "passed"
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
        "TEST-001",
        tailored=True,
    )

    assert report_path.is_file()
    assert report["generation_type"] == "tailored"
    assert report["overall_status"] == "passed"


def test_review_rejects_missing_artifact(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    (root / "output/resumes/TEST-001/resume.md").unlink()

    with pytest.raises(ResumeReviewError, match="missing"):
        review_generation(root, "TEST-001")


def test_review_rejects_manifest_path_traversal(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        artifact_path="../outside.md",
    )

    with pytest.raises(ResumeReviewError, match="Unsafe artifact path"):
        review_generation(root, "TEST-001")


def test_review_rejects_manifest_format_mismatch(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    manifest_path = root / "output/resumes/TEST-001/manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["formats"] = ["pdf"]
    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ResumeReviewError, match="do not match"):
        review_generation(root, "TEST-001")


def test_review_rejects_invalid_job_id(tmp_path: Path) -> None:
    with pytest.raises(ResumeReviewError, match="Invalid job ID"):
        review_generation(tmp_path, "../outside")


def test_review_rejects_wrong_manifest_job_id(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    manifest_path = root / "output/resumes/TEST-001/manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["job_id"] = "OTHER-JOB"
    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ResumeReviewError, match="does not match"):
        review_generation(root, "TEST-001")


def test_review_report_does_not_modify_generated_resume(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    resume_path = root / "output/resumes/TEST-001/resume.md"
    original = resume_path.read_bytes()

    review_generation(root, "TEST-001")

    assert resume_path.read_bytes() == original

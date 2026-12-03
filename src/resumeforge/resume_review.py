"""Read-only integrity review for generated ResumeForge documents.

The review service supports both standard and tailored generation manifests.
It never changes a generated resume, career record, selection, or tailoring plan.
Only the separate review report is written.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

import yaml

MANIFEST_NAMES = {
    "standard": "manifest.yaml",
    "tailored": "tailoring-manifest.yaml",
}

REVIEW_REPORT_NAME = "review-report.yaml"

FORMAT_EXTENSIONS = {
    "markdown": ".md",
    "docx": ".docx",
    "pdf": ".pdf",
}


class ResumeReviewError(Exception):
    """Raised when a generation review cannot be completed."""


def _safe_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*",
        job_id,
    ):
        raise ResumeReviewError("Invalid job ID.")
    return job_id


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _load_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ResumeReviewError(f"Generation manifest not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ResumeReviewError(f"Could not read manifest {path}: {error}") from error

    if not isinstance(document, dict):
        raise ResumeReviewError("Generation manifest must contain a YAML mapping.")

    return document


def _resolve_artifact(root: Path, relative_path: str) -> Path:
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ResumeReviewError("Manifest contains an empty artifact path.")

    windows_path = PureWindowsPath(relative_path)
    normalized_path = relative_path.replace("\\", "/")
    candidate_path = Path(normalized_path)

    if (
        candidate_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or ".." in candidate_path.parts
        or ".." in windows_path.parts
    ):
        raise ResumeReviewError(f"Unsafe artifact path in manifest: {relative_path}")

    resolved = (root / candidate_path).resolve()

    if not resolved.is_relative_to(root):
        raise ResumeReviewError(f"Artifact path escapes the workspace: {relative_path}")

    return resolved


def _extract_markdown(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ResumeReviewError("Markdown output is not valid UTF-8.") from error


def _extract_docx(content: bytes) -> str:
    try:
        from docx import Document
    except ImportError as error:
        raise ResumeReviewError(
            "DOCX review requires the optional document dependencies. "
            "Install them with: python -m pip install -e '.[documents]'"
        ) from error

    try:
        document = Document(io.BytesIO(content))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
        table_text = [
            cell.text for table in document.tables for row in table.rows for cell in row.cells
        ]
    except Exception as error:
        raise ResumeReviewError(f"DOCX structure could not be read: {error}") from error

    return "\n".join((*paragraphs, *table_text))


def _extract_pdf(content: bytes) -> tuple[str, int]:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise ResumeReviewError(
            "PDF review requires the optional document dependencies. "
            "Install them with: python -m pip install -e '.[documents]'"
        ) from error

    try:
        reader = PdfReader(io.BytesIO(content), strict=True)

        if reader.is_encrypted:
            raise ResumeReviewError("PDF is encrypted and cannot be reviewed.")

        page_text = [page.extract_text() or "" for page in reader.pages]
    except ResumeReviewError:
        raise
    except Exception as error:
        raise ResumeReviewError(f"PDF structure could not be read: {error}") from error

    return "\n".join(page_text), len(reader.pages)


def _inspect_artifact(
    root: Path,
    artifact: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(artifact, dict):
        raise ResumeReviewError("Every generated_files entry must be a mapping.")

    output_format = artifact.get("format")
    relative_path = artifact.get("path")

    if output_format not in FORMAT_EXTENSIONS:
        raise ResumeReviewError(f"Unsupported manifest output format: {output_format!r}")

    path = _resolve_artifact(root, relative_path)

    if path.suffix.lower() != FORMAT_EXTENSIONS[output_format]:
        raise ResumeReviewError(
            f"File extension does not match declared format for {relative_path}."
        )

    if not path.is_file():
        raise ResumeReviewError(f"Generated output is missing: {relative_path}")

    try:
        content = path.read_bytes()
    except OSError as error:
        raise ResumeReviewError(
            f"Could not read generated output {relative_path}: {error}"
        ) from error

    if not content:
        raise ResumeReviewError(f"Generated output is empty: {relative_path}")

    page_count = None

    if output_format == "markdown":
        extracted_text = _extract_markdown(content)
    elif output_format == "docx":
        if not content.startswith(b"PK"):
            raise ResumeReviewError(f"DOCX file has an invalid ZIP signature: {relative_path}")

        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ResumeReviewError(
                        f"DOCX package is missing word/document.xml: {relative_path}"
                    )
                if archive.testzip() is not None:
                    raise ResumeReviewError(
                        f"DOCX package contains a corrupt member: {relative_path}"
                    )
        except zipfile.BadZipFile as error:
            raise ResumeReviewError(f"DOCX package is corrupt: {relative_path}") from error

        extracted_text = _extract_docx(content)
    else:
        if not content.startswith(b"%PDF-"):
            raise ResumeReviewError(f"PDF file has an invalid signature: {relative_path}")

        extracted_text, page_count = _extract_pdf(content)

        if page_count < 1:
            raise ResumeReviewError(f"PDF contains no pages: {relative_path}")

    if not extracted_text.strip():
        raise ResumeReviewError(f"No readable text could be extracted from {relative_path}")

    result = {
        "format": output_format,
        "path": relative_path,
        "size_bytes": len(content),
        "sha256": _sha256(content),
        "readable": True,
        "extracted_character_count": len(extracted_text.strip()),
        "validation_status": "passed",
    }

    if page_count is not None:
        result["page_count"] = page_count

    return result


def review_generation(
    root: str | Path,
    job_id: str,
    *,
    tailored: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """Inspect generated outputs and write a separate integrity report."""
    safe_job_id = _safe_job_id(job_id)
    project_root = Path(root).expanduser().resolve()
    output_directory = project_root / "output" / "resumes" / safe_job_id
    manifest_name = MANIFEST_NAMES["tailored" if tailored else "standard"]
    manifest_path = output_directory / manifest_name
    report_path = output_directory / REVIEW_REPORT_NAME

    try:
        manifest_content = manifest_path.read_bytes()
    except OSError as error:
        raise ResumeReviewError(
            f"Could not read generation manifest {manifest_path}: {error}"
        ) from error

    manifest = _load_manifest(manifest_path)

    if manifest.get("job_id") != safe_job_id:
        raise ResumeReviewError("Manifest job ID does not match the requested job ID.")

    generated_files = manifest.get("generated_files")

    if not isinstance(generated_files, list) or not generated_files:
        raise ResumeReviewError("Manifest does not contain a nonempty generated_files list.")

    declared_formats = manifest.get("formats")

    if not isinstance(declared_formats, list) or not declared_formats:
        raise ResumeReviewError("Manifest does not contain a nonempty formats list.")

    artifact_formats = [
        item.get("format") if isinstance(item, dict) else None for item in generated_files
    ]

    if artifact_formats != declared_formats:
        raise ResumeReviewError("Manifest formats do not match the formats in generated_files.")

    artifacts = []
    for artifact in generated_files:
        artifacts.append(_inspect_artifact(project_root, artifact))

    report = {
        "review_version": 1,
        "job_id": safe_job_id,
        "generation_type": "tailored" if tailored else "standard",
        "reviewed_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "overall_status": "passed",
        "user_review_status": "pending",
        "source_manifest": {
            "path": str(manifest_path.relative_to(project_root)),
            "sha256": _sha256(manifest_content),
            "size_bytes": len(manifest_content),
        },
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "checks": [
            {
                "check_id": "manifest_consistency",
                "status": "passed",
                "details": "Declared formats match the generated artifact entries.",
            },
            {
                "check_id": "output_integrity",
                "status": "passed",
                "details": (
                    "All generated artifacts exist, are nonempty, and have "
                    "valid readable structures."
                ),
            },
            {
                "check_id": "artifact_fingerprints",
                "status": "passed",
                "details": "SHA-256 hashes and file sizes were recorded for every artifact.",
            },
        ],
        "issues": [],
        "warnings": [],
        "limitations": [
            (
                "This report verifies file integrity and readability, "
                "not factual accuracy or suitability for submission."
            ),
            "A successful automated review does not constitute user approval.",
            (
                "Hashes record the state observed during this review; they do "
                "not establish when an artifact was originally generated."
            ),
        ],
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = report_path.with_suffix(report_path.suffix + ".tmp")

    try:
        temporary_path.write_text(
            yaml.safe_dump(
                report,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            ),
            encoding="utf-8",
            newline="\n",
        )
        temporary_path.replace(report_path)
    except OSError as error:
        temporary_path.unlink(missing_ok=True)
        raise ResumeReviewError(f"Could not write review report {report_path}: {error}") from error

    return report_path, report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run read-only integrity checks on generated ResumeForge resumes."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="ResumeForge workspace root (defaults to the current directory).",
    )

    commands = parser.add_subparsers(dest="command", required=True)
    review_parser = commands.add_parser(
        "review",
        help="Review generated outputs and write an integrity report.",
    )
    review_parser.add_argument("job_id")
    review_parser.add_argument(
        "--tailored",
        action="store_true",
        help="Review tailored output using tailoring-manifest.yaml.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        report_path, report = review_generation(
            args.root,
            args.job_id,
            tailored=args.tailored,
        )
    except (ResumeReviewError, OSError) as error:
        parser.exit(2, f"Error: {error}\n")

    print(f"Review report generated: {report_path}")
    print(f"Overall status: {report['overall_status']}")
    print(f"Artifacts reviewed: {report['artifact_count']}")
    print("User review status: pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

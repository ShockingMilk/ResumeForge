"""Read-only integrity and quality review for generated ResumeForge documents.

The review service supports both standard and tailored generation manifests.
It never changes a generated resume, career record, selection, or tailoring
plan. Only the separate review report is written.

Automated checks can verify file integrity and compare rendered content with
the generation manifest. They cannot establish factual accuracy or decide
whether a resume is suitable for submission; those remain human decisions.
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
HUMAN_DECISIONS = {"approved", "rejected", "changes_requested"}
CROSS_FORMAT_SIMILARITY_THRESHOLD = 0.90


class ResumeReviewError(Exception):
    """Raised when a generation review cannot be completed."""


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _safe_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*", job_id
    ):
        raise ResumeReviewError("Invalid job ID.")
    return job_id


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _load_yaml_mapping(path: Path, description: str) -> dict[str, Any]:
    if not path.is_file():
        raise ResumeReviewError(f"{description} not found: {path}")

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ResumeReviewError(
            f"Could not read {description} {path}: {error}"
        ) from error

    if not isinstance(document, dict):
        raise ResumeReviewError(f"{description} must contain a YAML mapping.")

    return document


def _resolve_workspace_path(
    root: Path,
    relative_path: str,
    description: str,
) -> Path:
    """Resolve a manifest path while preventing workspace traversal."""

    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ResumeReviewError(f"Manifest contains an empty {description} path.")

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
        raise ResumeReviewError(
            f"Unsafe manifest path for {description}: {relative_path}"
        )

    resolved_root = root.resolve()
    resolved_path = (resolved_root / candidate_path).resolve()

    if not resolved_path.is_relative_to(resolved_root):
        raise ResumeReviewError(
            f"Unsafe manifest path for {description}: {relative_path}"
        )

    return resolved_path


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
            cell.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        ]
    except Exception as error:
        raise ResumeReviewError(
            f"DOCX structure could not be read: {error}"
        ) from error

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
        raise ResumeReviewError(
            f"PDF structure could not be read: {error}"
        ) from error

    return "\n".join(page_text), len(reader.pages)


def _inspect_artifact(
    root: Path,
    artifact: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """Validate one output and return its report metadata and extracted text."""

    if not isinstance(artifact, dict):
        raise ResumeReviewError("Every generated_files entry must be a mapping.")

    output_format = artifact.get("format")
    relative_path = artifact.get("path")

    if output_format not in FORMAT_EXTENSIONS:
        raise ResumeReviewError(
            f"Unsupported manifest output format: {output_format!r}"
        )

    path = _resolve_workspace_path(root, relative_path, "artifact")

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
            raise ResumeReviewError(
                f"DOCX file has an invalid ZIP signature: {relative_path}"
            )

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
            raise ResumeReviewError(
                f"DOCX package is corrupt: {relative_path}"
            ) from error

        extracted_text = _extract_docx(content)

    else:
        if not content.startswith(b"%PDF-"):
            raise ResumeReviewError(
                f"PDF file has an invalid signature: {relative_path}"
            )

        extracted_text, page_count = _extract_pdf(content)

        if page_count < 1:
            raise ResumeReviewError(f"PDF contains no pages: {relative_path}")

    if not extracted_text.strip():
        raise ResumeReviewError(
            f"No readable text could be extracted from {relative_path}"
        )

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

    return result, extracted_text


def _tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", value.casefold())


def _comparison_tokens(value: str) -> set[str]:
    """Normalize extracted text for comparisons across renderers."""

    tokens = _tokens(value)
    normalized: set[str] = set()

    skip_next = False

    for token in tokens:
        if skip_next:
            skip_next = False
            continue

        if token == "page":
            skip_next = True
            continue

        if re.fullmatch(r"page\d+", token):
            continue

        normalized.add(token)

    return normalized


def _contains_phrase(document_text: str, expected_text: str) -> bool:
    expected = _tokens(expected_text)
    actual = _tokens(document_text)

    if not expected:
        return True

    if len(expected) > len(actual):
        return False

    expected_length = len(expected)

    return any(
        actual[index : index + expected_length] == expected
        for index in range(len(actual) - expected_length + 1)
    )


def _is_meaningful_phrase(value: str) -> bool:
    normalized = " ".join(value.split())
    return len(normalized) >= 3 and bool(_tokens(normalized))


def _duplicate_fragments(text: str) -> list[str]:
    """Find repeated substantial lines within a single rendered artifact."""

    seen: set[str] = set()
    duplicates: list[str] = []

    for line in text.splitlines():
        normalized = " ".join(line.split()).casefold()
        words = _tokens(normalized)

        if len(normalized) < 28 or len(words) < 4:
            continue

        if normalized in seen and normalized not in duplicates:
            duplicates.append(normalized)
        else:
            seen.add(normalized)

    return duplicates


def _check_content_inventory(
    manifest: dict[str, Any],
    artifact_texts: list[tuple[dict[str, Any], str]],
) -> dict[str, Any]:
    """Check that expected document content appears in every output."""

    inventory = manifest.get("content_inventory")

    if not isinstance(inventory, list) or not inventory:
        return {
            "check_id": "expected_content_coverage",
            "status": "not_evaluated",
            "details": (
                "The manifest has no content_inventory. Regenerate with a "
                "generation version that records rendered document content."
            ),
            "missing_item_count": 0,
            "missing_content": [],
        }

    expected_items = [
        item.strip()
        for item in inventory
        if isinstance(item, str) and _is_meaningful_phrase(item)
    ]

    if not expected_items:
        return {
            "check_id": "expected_content_coverage",
            "status": "warning",
            "details": "The content inventory contains no usable text entries.",
            "missing_item_count": 0,
            "missing_content": [],
        }

    missing: list[dict[str, str]] = []

    for artifact, text in artifact_texts:
        for expected in expected_items:
            if not _contains_phrase(text, expected):
                missing.append(
                    {
                        "path": str(artifact.get("path", "")),
                        "expected_text": expected,
                    }
                )

    return {
        "check_id": "expected_content_coverage",
        "status": "warning" if missing else "passed",
        "details": (
            f"{len(missing)} expected content item(s) were not found "
            "in their corresponding generated output(s)."
            if missing
            else (
                f"All {len(expected_items)} expected content item(s) "
                "were found in every generated output."
            )
        ),
        "missing_item_count": len(missing),
        "missing_content": missing,
    }


def _check_duplicate_content(
    artifact_texts: list[tuple[dict[str, Any], str]],
) -> dict[str, Any]:
    duplicates: list[dict[str, str]] = []

    for artifact, text in artifact_texts:
        for fragment in _duplicate_fragments(text):
            duplicates.append(
                {
                    "path": str(artifact.get("path", "")),
                    "fragment": fragment,
                }
            )

    return {
        "check_id": "duplicate_content",
        "status": "warning" if duplicates else "passed",
        "details": (
            f"Found {len(duplicates)} repeated substantial line(s)."
            if duplicates
            else "No repeated substantial lines were detected."
        ),
        "duplicate_count": len(duplicates),
        "duplicates": duplicates,
    }


def _load_excluded_text(
    root: Path,
    manifest: dict[str, Any],
) -> tuple[list[dict[str, str]], str | None]:
    """Load excluded original text only when the tailoring plan hash matches."""

    excluded_ids = manifest.get("excluded_item_ids", [])

    if not isinstance(excluded_ids, list):
        return [], "The manifest excluded_item_ids field is not a list."

    if not excluded_ids:
        return [], None

    if any(
        not isinstance(item_id, str) or not item_id.strip()
        for item_id in excluded_ids
    ):
        return [], "The manifest contains an invalid excluded item ID."

    tailoring_file = manifest.get("source_tailoring_file")
    expected_hash = manifest.get("source_tailoring_sha256")

    if not isinstance(tailoring_file, str) or not tailoring_file:
        return [], "The manifest does not identify its source tailoring plan."

    if not isinstance(expected_hash, str) or not re.fullmatch(
        r"[0-9a-f]{64}", expected_hash
    ):
        return [], "The manifest does not contain a valid source tailoring SHA-256."

    try:
        plan_path = _resolve_workspace_path(
            root, tailoring_file, "source tailoring"
        )
        plan_content = plan_path.read_bytes()
    except (OSError, ResumeReviewError) as error:
        return [], f"Could not read the source tailoring plan: {error}"

    if _sha256(plan_content) != expected_hash:
        return [], (
            "The source tailoring plan changed after generation. "
            "Excluded-content validation was not evaluated."
        )

    try:
        plan = yaml.safe_load(plan_content.decode("utf-8"))
    except (UnicodeError, yaml.YAMLError) as error:
        return [], f"Could not parse the source tailoring plan: {error}"

    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        return [], "The source tailoring plan does not contain a valid items list."

    excluded_set = set(excluded_ids)
    excluded_text: list[dict[str, str]] = []

    for item in plan["items"]:
        if not isinstance(item, dict):
            continue

        item_id = item.get("item_id")
        if item_id not in excluded_set:
            continue

        original_text = item.get("original_text")
        if isinstance(original_text, str) and _is_meaningful_phrase(original_text):
            excluded_text.append(
                {
                    "item_id": item_id,
                    "original_text": original_text,
                }
            )

    found_ids = {item["item_id"] for item in excluded_text}
    missing_ids = excluded_set - found_ids

    if missing_ids:
        return [], (
            "The tailoring plan did not provide original text for every "
            "excluded item: " + ", ".join(sorted(missing_ids))
        )

    return excluded_text, None


def _check_excluded_content(
    root: Path,
    manifest: dict[str, Any],
    artifact_texts: list[tuple[dict[str, Any], str]],
    *,
    tailored: bool,
) -> dict[str, Any]:
    if not tailored:
        return {
            "check_id": "excluded_content",
            "status": "not_applicable",
            "details": "Excluded-item leakage checks apply to tailored generation.",
            "possible_leak_count": 0,
            "matches": [],
        }

    excluded_text, limitation = _load_excluded_text(root, manifest)

    if limitation:
        return {
            "check_id": "excluded_content",
            "status": "not_evaluated",
            "details": limitation,
            "possible_leak_count": 0,
            "matches": [],
        }

    matches: list[dict[str, str]] = []

    for artifact, artifact_text in artifact_texts:
        for item in excluded_text:
            if _contains_phrase(artifact_text, item["original_text"]):
                matches.append(
                    {
                        "path": str(artifact.get("path", "")),
                        "item_id": item["item_id"],
                        "original_text": item["original_text"],
                    }
                )

    return {
        "check_id": "excluded_content",
        "status": "warning" if matches else "passed",
        "details": (
            "Excluded content may appear in generated output(s): "
            f"found {len(matches)} possible match(es)."
            if matches
            else (
                f"None of the {len(excluded_text)} excluded content item(s) "
                "were detected in generated output(s)."
            )
        ),
        "possible_leak_count": len(matches),
        "matches": matches,
    }

def _token_set_similarity(first: str, second: str) -> float:
    """Compare shared content while tolerating small renderer differences."""

    first_tokens = _comparison_tokens(first)
    second_tokens = _comparison_tokens(second)

    if not first_tokens and not second_tokens:
        return 1.0

    if not first_tokens or not second_tokens:
        return 0.0

    shared_tokens = first_tokens & second_tokens

    first_coverage = len(shared_tokens) / len(first_tokens)
    second_coverage = len(shared_tokens) / len(second_tokens)

    return min(first_coverage, second_coverage)

def _check_cross_format_consistency(
    artifact_texts: list[tuple[dict[str, Any], str]],
) -> dict[str, Any]:
    """Compare extracted content while tolerating renderer layout differences."""

    if len(artifact_texts) < 2:
        return {
            "check_id": "cross_format_consistency",
            "status": "not_applicable",
            "details": "Only one output format was generated.",
            "comparisons": [],
        }

    comparisons: list[dict[str, Any]] = []
    baseline_artifact, baseline_text = artifact_texts[0]

    for artifact, text in artifact_texts[1:]:
        similarity = _token_set_similarity(baseline_text, text)
        passed = similarity >= CROSS_FORMAT_SIMILARITY_THRESHOLD

        comparisons.append(
            {
                "baseline_path": str(baseline_artifact.get("path", "")),
                "comparison_path": str(artifact.get("path", "")),
                "similarity": round(similarity, 5),
                "status": "passed" if passed else "warning",
            }
        )

    failed = [item for item in comparisons if item["status"] != "passed"]

    return {
        "check_id": "cross_format_consistency",
        "status": "warning" if failed else "passed",
        "details": (
            "Extracted content differs between "
            f"{len(failed)} output comparison(s)."
            if failed
            else "Generated formats contain substantially consistent extracted text."
        ),
        "comparisons": comparisons,
    }


def _check_generation_warnings(manifest: dict[str, Any]) -> dict[str, Any]:
    warnings = manifest.get("warnings", [])

    if not isinstance(warnings, list):
        normalized = ["The generation manifest warnings field is not a list."]
    else:
        normalized = [
            str(warning).strip()
            for warning in warnings
            if isinstance(warning, (str, int, float))
            and str(warning).strip()
        ]

    return {
        "check_id": "generation_warnings",
        "status": "warning" if normalized else "passed",
        "details": (
            f"The generation manifest contains {len(normalized)} warning(s)."
            if normalized
            else "The generation manifest contains no warnings."
        ),
        "warnings": normalized,
    }


def _fingerprint_signature(report: dict[str, Any]) -> tuple[Any, ...]:
    source_manifest = report.get("source_manifest", {})
    artifacts = report.get("artifacts", [])

    source_hash = (
        source_manifest.get("sha256")
        if isinstance(source_manifest, dict)
        else None
    )

    artifact_hashes = tuple(
        sorted(
            (item.get("path"), item.get("sha256"))
            for item in artifacts
            if isinstance(item, dict)
        )
    )

    return source_hash, artifact_hashes


def _save_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")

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
        temporary_path.replace(path)
    except OSError as error:
        temporary_path.unlink(missing_ok=True)
        raise ResumeReviewError(
            f"Could not write review report {path}: {error}"
        ) from error


def _load_existing_report(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None

    try:
        report = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError):
        return None

    return report if isinstance(report, dict) else None


def review_generation(
    root: str | Path,
    job_id: str,
    *,
    tailored: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """Inspect generated outputs and write a separate integrity/quality report."""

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

    manifest = _load_yaml_mapping(manifest_path, "Generation manifest")

    if manifest.get("job_id") != safe_job_id:
        raise ResumeReviewError(
            "Manifest job ID does not match the requested job ID."
        )

    generated_files = manifest.get("generated_files")

    if not isinstance(generated_files, list) or not generated_files:
        raise ResumeReviewError(
            "Manifest does not contain a nonempty generated_files list."
        )

    declared_formats = manifest.get("formats")

    if not isinstance(declared_formats, list) or not declared_formats:
        raise ResumeReviewError(
            "Manifest does not contain a nonempty formats list."
        )

    artifact_formats = [
        item.get("format") if isinstance(item, dict) else None
        for item in generated_files
    ]

    if artifact_formats != declared_formats:
        raise ResumeReviewError(
            "Manifest formats do not match the formats in generated_files."
        )

    artifacts: list[dict[str, Any]] = []
    artifact_texts: list[tuple[dict[str, Any], str]] = []

    for artifact in generated_files:
        inspected, extracted_text = _inspect_artifact(project_root, artifact)
        artifacts.append(inspected)
        artifact_texts.append((inspected, extracted_text))

    checks = [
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
        _check_content_inventory(manifest, artifact_texts),
        _check_duplicate_content(artifact_texts),
        _check_excluded_content(
            project_root,
            manifest,
            artifact_texts,
            tailored=tailored,
        ),
        _check_cross_format_consistency(artifact_texts),
        _check_generation_warnings(manifest),
    ]

    warning_checks = [
        check for check in checks if check.get("status") == "warning"
    ]

    report = {
        "review_version": 2,
        "job_id": safe_job_id,
        "generation_type": "tailored" if tailored else "standard",
        "reviewed_at": _now(),
        "overall_status": "passed",
        "quality_status": "warning" if warning_checks else "passed",
        "user_review_status": "pending",
        "human_review": {"status": "pending"},
        "source_manifest": {
            "path": str(manifest_path.relative_to(project_root)),
            "sha256": _sha256(manifest_content),
            "size_bytes": len(manifest_content),
        },
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "checks": checks,
        "warnings": [
            *[
                str(check["details"])
                for check in checks
                if check.get("status") in {"warning", "not_evaluated"}
            ],
            *[
                (
                    f"Expected content missing from {item['path']}: "
                    f"{item['expected_text']}"
                )
                for check in checks
                if check.get("check_id") == "expected_content_coverage"
                for item in check.get("missing_content", [])
            ],
            *[
                str(warning)
                for check in checks
                if check.get("check_id") == "generation_warnings"
                for warning in check.get("warnings", [])
            ],
        ],
        "limitations": [
            (
                "This report verifies file integrity and performs limited "
                "content-presence and consistency checks. It does not verify "
                "the factual accuracy of career claims."
            ),
            "A successful automated review does not constitute user approval.",
            (
                "Hashes record the state observed during this review; they do "
                "not establish when an artifact was originally generated."
            ),
            (
                "Text extraction and similarity checks may be affected by "
                "formatting, line wrapping, fonts, and PDF extraction behavior."
            ),
        ],
    }

    previous_report = _load_existing_report(report_path)

    if previous_report is not None:
        previous_human_review = previous_report.get("human_review")

        if (
            isinstance(previous_human_review, dict)
            and previous_human_review.get("status") == "completed"
        ):
            if _fingerprint_signature(previous_report) == _fingerprint_signature(report):
                report["human_review"] = previous_human_review
                report["user_review_status"] = "completed"
            else:
                report["warnings"].append(
                    "The previous human review is stale because the generated "
                    "manifest or an output changed. A new human review is required."
                )

    _save_report(report_path, report)
    return report_path, report


def _current_fingerprints(
    root: Path,
    job_id: str,
    *,
    tailored: bool,
) -> dict[str, Any]:
    """Recompute manifest and artifact hashes before recording a decision."""

    output_directory = root / "output" / "resumes" / job_id
    manifest_path = output_directory / MANIFEST_NAMES[
        "tailored" if tailored else "standard"
    ]

    try:
        manifest_content = manifest_path.read_bytes()
    except OSError as error:
        raise ResumeReviewError(
            f"Could not read generation manifest: {error}"
        ) from error

    manifest = _load_yaml_mapping(manifest_path, "Generation manifest")

    if manifest.get("job_id") != job_id:
        raise ResumeReviewError(
            "Manifest job ID does not match the requested job ID."
        )

    generated_files = manifest.get("generated_files")

    if not isinstance(generated_files, list) or not generated_files:
        raise ResumeReviewError(
            "Manifest does not contain generated output files."
        )

    artifacts: list[dict[str, str]] = []

    for artifact in generated_files:
        inspected, _ = _inspect_artifact(root, artifact)
        artifacts.append(
            {
                "path": inspected["path"],
                "sha256": inspected["sha256"],
            }
        )

    return {
        "source_manifest": {
            "path": str(manifest_path.relative_to(root)),
            "sha256": _sha256(manifest_content),
        },
        "artifacts": sorted(
            artifacts,
            key=lambda item: item["path"],
        ),
    }


def record_human_review(
    root: str | Path,
    job_id: str,
    *,
    reviewer: str,
    decision: str,
    notes: str = "",
    tailored: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """Record a human decision only if the reviewed files are still unchanged."""

    safe_job_id = _safe_job_id(job_id)

    if not isinstance(decision, str) or decision not in HUMAN_DECISIONS:
        raise ResumeReviewError(
            "Decision must be one of: " + ", ".join(sorted(HUMAN_DECISIONS))
        )

    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ResumeReviewError("A reviewer name or identifier is required.")

    if not isinstance(notes, str):
        raise ResumeReviewError("Review notes must be text.")

    project_root = Path(root).expanduser().resolve()
    report_path = (
        project_root
        / "output"
        / "resumes"
        / safe_job_id
        / REVIEW_REPORT_NAME
    )

    report = _load_yaml_mapping(report_path, "Review report")

    if report.get("job_id") != safe_job_id:
        raise ResumeReviewError(
            "Review report job ID does not match the requested job ID."
        )

    if report.get("generation_type") != (
        "tailored" if tailored else "standard"
    ):
        raise ResumeReviewError(
            "Review report generation type does not match the requested type."
        )

    report_manifest = report.get("source_manifest")
    report_artifacts = report.get("artifacts", [])

    if not isinstance(report_manifest, dict) or not isinstance(
        report_artifacts, list
    ):
        raise ResumeReviewError(
            "Review report is missing its source fingerprints."
        )

    current = _current_fingerprints(
        project_root,
        safe_job_id,
        tailored=tailored,
    )

    report_signature = _fingerprint_signature(report)
    current_signature = (
        current["source_manifest"]["sha256"],
        tuple(
            sorted(
                (item["path"], item["sha256"])
                for item in current["artifacts"]
            )
        ),
    )

    if report_signature != current_signature:
        raise ResumeReviewError(
            "The review is stale: the generated manifest or output files "
            "changed after the review. Run the review command again "
            "before recording a human decision."
        )

    human_review = {
        "status": "completed",
        "decision": decision,
        "reviewer": reviewer.strip(),
        "reviewed_at": _now(),
        "notes": notes.strip(),
        "fingerprints": {
            "source_manifest_sha256": current["source_manifest"]["sha256"],
            "artifacts": current["artifacts"],
        },
    }

    report["human_review"] = human_review
    report["user_review_status"] = "completed"
    report["human_review_updated_at"] = human_review["reviewed_at"]

    _save_report(report_path, report)
    return report_path, report


def _build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Review generated ResumeForge resumes and record human decisions."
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

    decision_parser = commands.add_parser(
        "record-decision",
        help="Record a human review decision for unchanged generated files.",
    )
    decision_parser.add_argument("job_id")
    decision_parser.add_argument(
        "--reviewer",
        required=True,
        help="Reviewer name or identifier.",
    )
    decision_parser.add_argument(
        "--decision",
        required=True,
        choices=sorted(HUMAN_DECISIONS),
    )
    decision_parser.add_argument(
        "--notes",
        default="",
        help="Optional review notes.",
    )
    decision_parser.add_argument(
        "--tailored",
        action="store_true",
        help="Record a decision for a tailored generation review.",
    )

    return parser


def main(
    argv: list[str] | None = None,
    *,
    prog: str | None = None,
) -> int:
    parser = _build_parser(prog)
    args = parser.parse_args(argv)

    try:
        if args.command == "review":
            report_path, report = review_generation(
                args.root,
                args.job_id,
                tailored=args.tailored,
            )
            print(f"Review report generated: {report_path}")
            print(f"Overall status: {report['overall_status']}")
            print(f"Quality status: {report['quality_status']}")
            print(f"Artifacts reviewed: {report['artifact_count']}")
            print(f"User review status: {report['user_review_status']}")
            return 0

        if args.command == "record-decision":
            report_path, report = record_human_review(
                args.root,
                args.job_id,
                reviewer=args.reviewer,
                decision=args.decision,
                notes=args.notes,
                tailored=args.tailored,
            )
            print(f"Human review recorded: {report_path}")
            print(f"Decision: {report['human_review']['decision']}")
            return 0

    except (ResumeReviewError, OSError) as error:
        parser.exit(2, f"Error: {error}\n")

    parser.error("Unknown command.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

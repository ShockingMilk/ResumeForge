"""Reviewable, evidence-traceable resume tailoring workflow."""

from __future__ import annotations

import argparse
import copy
import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from resumeforge.content_analysis import analyze_content
from resumeforge.content_ranking import CONTENT_FIELDS, extract_content_items, rank_content_items
from resumeforge.content_refinement import (
    ContentRefinementError,
    suggest_refinement,
    validate_factual_anchors,
)
from resumeforge.document_renderers import (
    SUPPORTED_FORMATS,
    DocumentRenderError,
    render_document,
)
from resumeforge.requirement_prioritization import (
    RequirementPrioritizationError,
    load_priority_plan,
    validate_priority_plan,
)
from resumeforge.resume_document import _document_text_inventory
from resumeforge.resume_generation import (
    FORMAT_EXTENSIONS,
    ResumeGenerationError,
    _approved_records,
    _build_resume_document,
    _load_yaml,
    _require_verified_skills,
    load_selection,
)
from resumeforge.resume_profiles import (
    DEFAULT_PROFILE_ID,
    ResumeProfileError,
    load_resume_profile,
)

TAILORING_VERSION = 1
TAILORED_GENERATION_VERSION = 1

ITEM_DECISIONS = {"pending", "include", "exclude"}
WORDING_DECISIONS = {"original", "suggested", "custom"}


class ResumeTailoringError(Exception):
    """Raised when tailoring review or generation cannot proceed."""


def _safe_job_id(job_id: str) -> str:
    """Prevent path traversal through job IDs."""
    if not isinstance(job_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*",
        job_id,
    ):
        raise ResumeTailoringError("Invalid job ID.")

    return job_id


def _root(root: str | Path) -> Path:
    return Path(root).expanduser().resolve()


def _tailoring_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "tailoring" / f"{job_id}.yaml"


def _priority_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "priorities" / f"{job_id}.yaml"


def _match_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "matches" / f"{job_id}.yaml"


def _selection_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "selections" / f"{job_id}.yaml"


def _sha256(path: Path) -> str:
    if not path.is_file():
        raise ResumeTailoringError(f"Required source file not found: {path}")

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_yaml(
    path: Path,
    document: dict[str, Any],
    *,
    overwrite: bool,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise ResumeTailoringError(
            f"Tailoring file already exists: {path}. "
            "Use overwrite only when you intend to replace it."
        )

    temporary = path.with_suffix(path.suffix + ".tmp")

    try:
        temporary.write_text(
            yaml.safe_dump(
                document,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            ),
            encoding="utf-8",
            newline="\n",
        )
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise ResumeTailoringError(f"Unable to write {path}: {error}") from error


def _write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")

    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise ResumeTailoringError(f"Unable to write {path}: {error}") from error


def _load_sources(
    root: Path,
    job_id: str,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    list[dict[str, Any]],
]:
    """Load the approved selection, matching report, priority plan, and records."""
    try:
        selection = load_selection(root, job_id)

        if selection.get("status") != "approved":
            raise ResumeTailoringError(
                "The career-record selection must be approved before tailoring."
            )

        if selection.get("match_report_reviewed") is not True:
            raise ResumeTailoringError("The matching report must be reviewed before tailoring.")

        selected_records = _approved_records(root, selection)
        match_report = _load_yaml(_match_path(root, job_id))
        priority_plan = load_priority_plan(root, job_id)
        validate_priority_plan(priority_plan, job_id)

    except (
        ResumeGenerationError,
        RequirementPrioritizationError,
        OSError,
        yaml.YAMLError,
        ValueError,
    ) as error:
        raise ResumeTailoringError(str(error)) from error

    if match_report.get("job_id") != job_id:
        raise ResumeTailoringError("Matching report job ID does not match.")

    report_requirements = match_report.get("requirements")

    if not isinstance(report_requirements, list):
        raise ResumeTailoringError("Matching report requirements must be a list.")

    report_by_id = {
        item.get("requirement_id"): item for item in report_requirements if isinstance(item, dict)
    }

    for priority_item in priority_plan["requirements"]:
        requirement_id = priority_item["requirement_id"]
        report_item = report_by_id.get(requirement_id)

        if report_item is None:
            raise ResumeTailoringError(f"{requirement_id} is missing from the matching report.")

        if report_item.get("requirement_text") != priority_item["text"]:
            raise ResumeTailoringError(
                f"Requirement text changed for {requirement_id}. "
                "Recreate the priority plan before tailoring."
            )

    if len(report_by_id) != len(priority_plan["requirements"]):
        raise ResumeTailoringError(
            "The matching report and priority plan contain different requirement sets."
        )

    return selection, match_report, priority_plan, selected_records


def create_tailoring_draft(
    root: str | Path,
    job_id: str,
    *,
    overwrite: bool = False,
) -> Path:
    """Create a user-editable tailoring plan from approved source material."""
    job_id = _safe_job_id(job_id)
    project_root = _root(root)

    _, match_report, priority_plan, selected_records = _load_sources(
        project_root,
        job_id,
    )

    items = extract_content_items(selected_records)

    if not items:
        raise ResumeTailoringError(
            "No supported content items were found in the approved career records."
        )

    requirements = [
        {
            "requirement_id": item["requirement_id"],
            "text": item["text"],
            "classification": item["classification"],
            "priority": item["priority"],
            "match_classification": item.get(
                "match_classification",
                "insufficient",
            ),
            "category": item.get("category", "other"),
            "categories": item.get("categories", []),
            "skill_tags": item.get("skill_tags", []),
        }
        for item in priority_plan["requirements"]
    ]

    ranked_items = rank_content_items(items, requirements)
    analysis = analyze_content(ranked_items, requirements)

    for item in ranked_items:
        try:
            refinement = suggest_refinement(item["original_text"])
        except ContentRefinementError as error:
            raise ResumeTailoringError(
                f"Could not prepare refinement for {item['item_id']}: {error}"
            ) from error

        item["suggested_text"] = refinement["suggested_text"]
        item["suggestion_type"] = refinement["suggestion_type"]
        item["suggestion_reason"] = refinement["reason"]
        item["factual_anchors"] = refinement["factual_anchors"]
        item["anchor_check"] = refinement["anchor_check"]
        item["analysis_flags"] = analysis["item_flags"].get(
            item["item_id"],
            [],
        )

        item["decision"] = "pending"
        item["wording_decision"] = "original"
        item["approved_text"] = None
        item["item_review_status"] = "needs_review"
        item["user_notes"] = ""

    report_requirements = {item["requirement_id"]: item for item in match_report["requirements"]}

    for requirement in requirements:
        report_item = report_requirements[requirement["requirement_id"]]
        requirement["match_count"] = report_item.get("match_count", 0)
        requirement["assessment"] = report_item.get("assessment")

    selection_file = _selection_path(project_root, job_id)
    match_file = _match_path(project_root, job_id)
    priority_file = _priority_path(project_root, job_id)

    plan = {
        "tailoring_version": TAILORING_VERSION,
        "job_id": job_id,
        "created_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "review_status": "needs_user_review",
        "approval_status": "not_approved",
        "sources": {
            "selection_file": str(selection_file.relative_to(project_root)),
            "selection_sha256": _sha256(selection_file),
            "match_report": str(match_file.relative_to(project_root)),
            "match_report_sha256": _sha256(match_file),
            "priority_plan": str(priority_file.relative_to(project_root)),
            "priority_plan_sha256": _sha256(priority_file),
        },
        "requirements": requirements,
        "requirement_coverage": analysis["requirement_coverage"],
        "analysis_summary": analysis["summary"],
        "redundancy_pairs": analysis["redundancy_pairs"],
        "items": ranked_items,
        "instructions": (
            "Review every content item. Set decision to include or exclude "
            "and item_review_status to reviewed. For included items, choose "
            "original, suggested, or custom wording. For custom wording, "
            "enter approved_text. Finally set review_status to reviewed and "
            "approval_status to approved. No item is included automatically. "
            "Do not edit master career records from this file."
        ),
    }

    path = _tailoring_path(project_root, job_id)
    _write_yaml(path, plan, overwrite=overwrite)

    return path


def load_tailoring_plan(
    root: str | Path,
    job_id: str,
) -> dict[str, Any]:
    """Load a tailoring plan and check its identity and version."""
    job_id = _safe_job_id(job_id)
    path = _tailoring_path(_root(root), job_id)

    if not path.is_file():
        raise ResumeTailoringError(f"Tailoring plan not found: {path}")

    try:
        plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ResumeTailoringError(f"Unable to read tailoring plan: {error}") from error

    if not isinstance(plan, dict):
        raise ResumeTailoringError("Tailoring plan must be a YAML mapping.")

    if plan.get("tailoring_version") != TAILORING_VERSION:
        raise ResumeTailoringError("Unsupported tailoring plan version.")

    if plan.get("job_id") != job_id:
        raise ResumeTailoringError("Tailoring plan job ID does not match.")

    if not isinstance(plan.get("items"), list):
        raise ResumeTailoringError("Tailoring plan items must be a list.")

    return plan


def _current_item_text(
    record: dict[str, Any],
    item: dict[str, Any],
) -> str | None:
    """Resolve the original text for a content item."""
    value = record.get(item["field"])

    if item["index"] is None:
        return value if isinstance(value, str) else None

    if not isinstance(value, list):
        return None

    index = item["index"]

    if not isinstance(index, int) or isinstance(index, bool):
        return None

    if index < 0 or index >= len(value):
        return None

    return value[index] if isinstance(value[index], str) else None


def validate_tailoring_plan(
    root: str | Path,
    plan: dict[str, Any],
    job_id: str,
) -> None:
    """Validate approval, source freshness, item references, and wording."""
    project_root = _root(root)
    job_id = _safe_job_id(job_id)

    if plan.get("tailoring_version") != TAILORING_VERSION:
        raise ResumeTailoringError("Unsupported tailoring plan version.")

    if plan.get("job_id") != job_id:
        raise ResumeTailoringError("Tailoring plan job ID does not match.")

    if plan.get("review_status") != "reviewed":
        raise ResumeTailoringError("Tailoring plan has not been reviewed.")

    if plan.get("approval_status") != "approved":
        raise ResumeTailoringError("Tailoring plan has not been approved.")

    sources = plan.get("sources")

    if not isinstance(sources, dict):
        raise ResumeTailoringError("Tailoring plan source metadata is missing.")

    expected_sources = {
        "selection_sha256": _selection_path(project_root, job_id),
        "match_report_sha256": _match_path(project_root, job_id),
        "priority_plan_sha256": _priority_path(project_root, job_id),
    }

    for hash_field, source_path in expected_sources.items():
        if _sha256(source_path) != sources.get(hash_field):
            raise ResumeTailoringError(
                f"Source file changed since tailoring draft creation: "
                f"{source_path}. Create a new tailoring draft."
            )

    _, _, _, selected_records = _load_sources(project_root, job_id)

    records_by_id = {item["record_id"]: item for item in selected_records}

    expected_items = extract_content_items(selected_records)
    expected_item_ids = {item["item_id"] for item in expected_items}

    items = plan.get("items")

    if not isinstance(items, list) or not items:
        raise ResumeTailoringError("Tailoring plan has no content items.")

    seen_ids: set[str] = set()

    for item in items:
        if not isinstance(item, dict):
            raise ResumeTailoringError("Every tailoring item must be a mapping.")

        item_id = item.get("item_id")

        if not isinstance(item_id, str) or not item_id:
            raise ResumeTailoringError("A tailoring item has no item_id.")

        if item_id in seen_ids:
            raise ResumeTailoringError(f"Duplicate tailoring item: {item_id}")

        seen_ids.add(item_id)

        if item.get("decision") not in {"include", "exclude"}:
            raise ResumeTailoringError(f"{item_id} must be explicitly included or excluded.")

        if item.get("item_review_status") != "reviewed":
            raise ResumeTailoringError(f"{item_id} has not been reviewed.")

        record_id = item.get("record_id")

        if record_id not in records_by_id:
            raise ResumeTailoringError(f"{item_id} no longer belongs to an approved career record.")

        record_type = item.get("record_type")
        field = item.get("field")
        index = item.get("index")

        if not isinstance(record_type, str) or not isinstance(field, str):
            raise ResumeTailoringError(f"{item_id} has an invalid record type or field reference.")

        field_kind = CONTENT_FIELDS.get(record_type, {}).get(field)

        if field_kind is None:
            raise ResumeTailoringError(f"{item_id} references an unsupported career-content field.")

        if field_kind == "scalar" and index is not None:
            raise ResumeTailoringError(f"{item_id} has an invalid scalar-field index.")

        if field_kind == "list" and (
            not isinstance(index, int) or isinstance(index, bool) or index < 0
        ):
            raise ResumeTailoringError(f"{item_id} has an invalid list-field index.")

        expected_item_id = (
            f"{record_id}:{field}" if index is None else f"{record_id}:{field}:{index:03d}"
        )

        if item_id != expected_item_id:
            raise ResumeTailoringError(f"{item_id} does not match its record and field reference.")

        source_record = records_by_id[record_id]

        if record_type != source_record["record_type"]:
            raise ResumeTailoringError(f"{item_id} references a changed record type.")

        source_path = Path(source_record["path"])

        if _sha256(source_path) != item.get("source_record_sha256"):
            raise ResumeTailoringError(
                f"Source career record changed: {record_id}. Create a new tailoring draft."
            )

        current_text = _current_item_text(
            source_record["record"],
            item,
        )

        if current_text != item.get("original_text"):
            raise ResumeTailoringError(
                f"Original content changed for {item_id}. Create a new tailoring draft."
            )

        if item["decision"] == "exclude":
            continue

        wording = item.get("wording_decision")

        if wording not in {"original", "suggested", "custom"}:
            raise ResumeTailoringError(f"{item_id} has an invalid wording decision.")

        if wording == "original":
            chosen_text = item["original_text"]

        elif wording == "suggested":
            chosen_text = item.get("suggested_text")

            if not isinstance(chosen_text, str) or not chosen_text.strip():
                raise ResumeTailoringError(f"{item_id} has no suggested wording to approve.")

        else:
            chosen_text = item.get("approved_text")

            if not isinstance(chosen_text, str) or not chosen_text.strip():
                raise ResumeTailoringError(f"{item_id} requires approved_text for custom wording.")

        try:
            validate_factual_anchors(
                item["original_text"],
                chosen_text,
            )
        except ContentRefinementError as error:
            raise ResumeTailoringError(
                f"Factual-anchor check failed for {item_id}: {error}"
            ) from error

    missing_items = expected_item_ids - seen_ids
    unexpected_items = seen_ids - expected_item_ids

    if missing_items:
        raise ResumeTailoringError(
            "Tailoring plan is missing content items that require review: "
            + ", ".join(sorted(missing_items))
        )

    if unexpected_items:
        raise ResumeTailoringError(
            "Tailoring plan contains items that do not exist in the "
            "approved source records: " + ", ".join(sorted(unexpected_items))
        )


def _chosen_text(item: dict[str, Any]) -> str:
    wording = item["wording_decision"]

    if wording == "original":
        return item["original_text"]

    if wording == "suggested":
        return item["suggested_text"]

    return item["approved_text"]


def _apply_approved_items(
    selected_records: list[dict[str, Any]],
    all_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Apply every reviewed item decision to in-memory record copies."""
    items_by_record: dict[str, list[dict[str, Any]]] = {}

    for item in all_items:
        items_by_record.setdefault(
            item["record_id"],
            [],
        ).append(item)

    tailored_records: list[dict[str, Any]] = []

    for selected in selected_records:
        record_id = selected["record_id"]
        record_items = items_by_record.get(record_id, [])

        included_items = [item for item in record_items if item["decision"] == "include"]

        if not included_items:
            continue

        record_copy = copy.deepcopy(selected)
        record = record_copy["record"]

        by_field: dict[str, list[dict[str, Any]]] = {}

        for item in record_items:
            by_field.setdefault(
                item["field"],
                [],
            ).append(item)

        for field, field_kind in CONTENT_FIELDS.get(
            selected["record_type"],
            {},
        ).items():
            field_items = by_field.get(field, [])

            if not field_items:
                continue

            if field_kind == "scalar":
                included = [item for item in field_items if item["decision"] == "include"]

                record[field] = _chosen_text(included[0]) if included else ""

            elif field_kind == "list":
                included = [item for item in field_items if item["decision"] == "include"]

                included.sort(key=lambda item: item["index"])

                record[field] = [_chosen_text(item) for item in included]

        tailored_records.append(record_copy)

    if not tailored_records:
        raise ResumeTailoringError("No content items were approved for inclusion.")

    return tailored_records


def generate_tailored_resume(
    root: str | Path,
    job_id: str,
    *,
    profile_id: str = DEFAULT_PROFILE_ID,
    output_formats: tuple[str, ...] | list[str] = ("markdown",),
    overwrite: bool = False,
) -> tuple[Path, Path]:
    """Generate tailored outputs from a fully reviewed tailoring plan."""
    job_id = _safe_job_id(job_id)
    project_root = _root(root)

    plan = load_tailoring_plan(project_root, job_id)
    validate_tailoring_plan(project_root, plan, job_id)

    if not isinstance(output_formats, (tuple, list)) or not output_formats:
        raise ResumeTailoringError("At least one output format must be requested.")

    formats: list[str] = []

    for output_format in output_formats:
        if output_format not in SUPPORTED_FORMATS:
            raise ResumeTailoringError(
                f"Unsupported format {output_format!r}. "
                f"Supported formats: {', '.join(SUPPORTED_FORMATS)}."
            )

        if output_format not in formats:
            formats.append(output_format)

    selection = load_selection(project_root, job_id)
    selected_records = _approved_records(project_root, selection)

    tailored_records = _apply_approved_items(
        selected_records,
        plan["items"],
    )
    _require_verified_skills(tailored_records)

    profile_path = project_root / "data" / "personal" / "profile.yaml"
    profile = _load_yaml(profile_path) if profile_path.exists() else {}

    try:
        resume_profile = load_resume_profile(
            project_root,
            profile_id,
        )
    except ResumeProfileError as error:
        raise ResumeTailoringError(str(error)) from error

    posting = selection.get("posting", {})

    if not isinstance(posting, dict):
        posting = {}

    document = _build_resume_document(
        profile,
        posting,
        tailored_records,
        resume_profile,
    )

    output_directory = project_root / "output" / "resumes" / job_id

    output_paths = {
        output_format: output_directory / f"tailored-resume{FORMAT_EXTENSIONS[output_format]}"
        for output_format in formats
    }

    manifest_path = output_directory / "tailoring-manifest.yaml"

    if not overwrite:
        existing = [path for path in (*output_paths.values(), manifest_path) if path.exists()]

        if existing:
            raise ResumeTailoringError(
                "Tailored output already exists. Use overwrite only "
                "when intended: " + ", ".join(str(path) for path in existing)
            )

    rendered: dict[str, bytes] = {}

    try:
        for output_format in formats:
            rendered[output_format] = render_document(
                document,
                output_format,
            )
    except DocumentRenderError as error:
        raise ResumeTailoringError(str(error)) from error

    # Render all requested formats before writing any output.
    for output_format, content in rendered.items():
        _write_bytes(
            output_paths[output_format],
            content,
        )

    included_items = [
        {
            "item_id": item["item_id"],
            "record_id": item["record_id"],
            "record_type": item["record_type"],
            "field": item["field"],
            "index": item["index"],
            "original_text": item["original_text"],
            "approved_text": _chosen_text(item),
            "wording_decision": item["wording_decision"],
            "matched_requirement_ids": item["matched_requirement_ids"],
            "relevance_score": item["relevance_score"],
            "verification_status": item["verification_status"],
        }
        for item in plan["items"]
        if item["decision"] == "include"
    ]

    generated_files = [
        {
            "format": output_format,
            "path": str(output_paths[output_format].relative_to(project_root)),
        }
        for output_format in formats
    ]

    manifest = {
        "tailoring_manifest_version": 1,
        "tailored_generation_version": TAILORED_GENERATION_VERSION,
        "job_id": job_id,
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "resume_profile": {
            "profile_id": resume_profile["profile_id"],
            "name": resume_profile["name"],
            "version": resume_profile["version"],
        },
        "source_tailoring_file": str(
            _tailoring_path(
                project_root,
                job_id,
            ).relative_to(project_root)
        ),
        "source_tailoring_sha256": _sha256(_tailoring_path(project_root, job_id)),
        "source_selection_file": plan["sources"]["selection_file"],
        "source_match_report": plan["sources"]["match_report"],
        "source_priority_plan": plan["sources"]["priority_plan"],
        "source_hashes": {
            key: value for key, value in plan["sources"].items() if key.endswith("_sha256")
        },
        "content_inventory": _document_text_inventory(document),
        "formats": formats,
        "generated_files": generated_files,
        "included_items": included_items,
        "excluded_item_ids": [
            item["item_id"] for item in plan["items"] if item["decision"] == "exclude"
        ],
        "requirement_priorities": [
            {
                "requirement_id": item["requirement_id"],
                "classification": item["classification"],
                "priority": item["priority"],
            }
            for item in plan["requirements"]
        ],
        "record_count": len(tailored_records),
        "content_item_count": len(included_items),
        "warnings": [
            f"{item['record_id']} is marked unverified."
            for item in tailored_records
            if item["verification_status"] == "unverified"
        ],
        "master_records_modified": False,
    }

    _write_yaml(
        manifest_path,
        manifest,
        overwrite=overwrite,
    )

    return output_paths[formats[0]], manifest_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeforge-tailoring",
        description="Review and generate job-specific tailored resumes.",
    )

    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="ResumeForge workspace root.",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    draft = commands.add_parser(
        "draft",
        help="Create a tailoring review draft.",
    )
    draft.add_argument("job_id")
    draft.add_argument("--overwrite", action="store_true")

    show = commands.add_parser(
        "show",
        help="Display a tailoring plan.",
    )
    show.add_argument("job_id")

    validate = commands.add_parser(
        "validate",
        help="Validate approval and source freshness.",
    )
    validate.add_argument("job_id")

    generate = commands.add_parser(
        "generate",
        help="Generate an approved tailored resume.",
    )
    generate.add_argument("job_id")
    generate.add_argument(
        "--profile",
        default=DEFAULT_PROFILE_ID,
    )
    generate.add_argument(
        "--format",
        dest="formats",
        action="append",
        choices=SUPPORTED_FORMATS,
    )
    generate.add_argument("--overwrite", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = _root(args.root)

    try:
        if args.command == "draft":
            path = create_tailoring_draft(
                root,
                args.job_id,
                overwrite=args.overwrite,
            )
            print(f"Tailoring draft created: {path}")
            print("Review every item and explicitly approve the plan before generation.")
            return 0

        if args.command == "show":
            plan = load_tailoring_plan(root, args.job_id)
            print(
                yaml.safe_dump(
                    plan,
                    sort_keys=False,
                    allow_unicode=True,
                )
            )
            return 0

        if args.command == "validate":
            plan = load_tailoring_plan(root, args.job_id)
            validate_tailoring_plan(root, plan, args.job_id)
            print(f"Tailoring plan approved and valid: {args.job_id}")
            return 0

        if args.command == "generate":
            formats = args.formats or ["markdown"]

            output_path, manifest_path = generate_tailored_resume(
                root,
                args.job_id,
                profile_id=args.profile,
                output_formats=formats,
                overwrite=args.overwrite,
            )

            print(f"Tailored resume generated: {output_path}")
            print(f"Tailoring manifest generated: {manifest_path}")
            return 0

    except (
        ResumeTailoringError,
        ResumeGenerationError,
        ResumeProfileError,
        OSError,
        yaml.YAMLError,
    ) as error:
        parser.exit(2, f"Error: {error}\n")

    parser.error("Unknown command.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

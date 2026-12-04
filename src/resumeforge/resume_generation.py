"""
Multi-format resume generation from approved career-record selections.

The master career database is authoritative. This module consumes approved,
job-specific selections and resume profiles without modifying master career
records.

Resume content is assembled into a format-independent ResumeDocument.
Markdown, DOCX, and PDF renderers consume that same document model.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from resumeforge.document_renderers import (
    SUPPORTED_FORMATS,
    DocumentRenderError,
    render_document,
)
from resumeforge.resume_builder import (
    _apply_profile_section_order as _apply_profile_section_order,
)
from resumeforge.resume_builder import (
    _build_resume_document,
)
from resumeforge.resume_document import _document_text_inventory
from resumeforge.resume_errors import ResumeGenerationError
from resumeforge.resume_io import (
    _load_yaml,
    _now,
    _project_root,
    _write_bytes,
    _write_yaml,
)
from resumeforge.resume_profiles import (
    DEFAULT_PROFILE_ID,
    ResumeProfileError,
    list_resume_profiles,
    load_resume_profile,
)
from resumeforge.resume_selection import (
    _approved_records,
    _selection_path,
    create_selection_draft,
    load_selection,
)

GENERATION_VERSION = 2

FORMAT_EXTENSIONS = {
    "markdown": ".md",
    "docx": ".docx",
    "pdf": ".pdf",
}


def _output_directory(root: Path, job_id: str) -> Path:
    return root / "output" / "resumes" / job_id


def _normalize_output_formats(
    output_formats: tuple[str, ...] | list[str],
) -> tuple[str, ...]:
    """Validate requested formats and remove accidental duplicates."""

    if not isinstance(output_formats, (tuple, list)) or not output_formats:
        raise ResumeGenerationError("At least one output format must be requested.")

    normalized: list[str] = []

    for output_format in output_formats:
        if output_format not in SUPPORTED_FORMATS:
            raise ResumeGenerationError(
                f"Unsupported resume format: {output_format!r}. "
                f"Supported formats: {', '.join(SUPPORTED_FORMATS)}."
            )

        if output_format not in normalized:
            normalized.append(output_format)

    return tuple(normalized)


def generate_resume(
    root: str | Path | None,
    job_id: str,
    overwrite: bool = False,
    profile_id: str = DEFAULT_PROFILE_ID,
    output_formats: tuple[str, ...] | list[str] = ("markdown",),
) -> tuple[Path, Path]:
    """Generate one or more approved resume formats and a manifest.

    The default remains Markdown for compatibility with existing callers.

    The returned resume path is the first requested output. The manifest
    records every generated file and its format.
    """

    project_root = _project_root(root)

    try:
        resume_profile = load_resume_profile(
            project_root,
            profile_id,
        )
    except ResumeProfileError as exc:
        raise ResumeGenerationError(str(exc)) from exc

    formats = _normalize_output_formats(output_formats)

    selection = load_selection(project_root, job_id)
    selected = _approved_records(project_root, selection)

    profile_path = project_root / "data" / "personal" / "profile.yaml"
    profile = _load_yaml(profile_path) if profile_path.exists() else {}

    posting = selection.get("posting", {})
    if not isinstance(posting, dict):
        posting = {}

    document = _build_resume_document(
        profile,
        posting,
        selected,
        resume_profile,
    )

    output_directory = _output_directory(project_root, job_id)

    output_paths = {
        output_format: output_directory / f"resume{FORMAT_EXTENSIONS[output_format]}"
        for output_format in formats
    }

    manifest_path = output_directory / "manifest.yaml"

    if not overwrite:
        existing = [path for path in (*output_paths.values(), manifest_path) if path.exists()]

        if existing:
            raise ResumeGenerationError(
                "Output already exists. Use --overwrite to replace: "
                + ", ".join(str(path) for path in existing)
            )

    # Render all requested formats before writing any output files.
    rendered_outputs: dict[str, bytes] = {}

    try:
        for output_format in formats:
            rendered_outputs[output_format] = render_document(
                document,
                output_format,
            )
    except DocumentRenderError as exc:
        raise ResumeGenerationError(str(exc)) from exc

    output_directory.mkdir(parents=True, exist_ok=True)

    for output_format, content in rendered_outputs.items():
        _write_bytes(
            output_paths[output_format],
            content,
        )

    generated_files = [
        {
            "format": output_format,
            "path": str(output_paths[output_format].relative_to(project_root)),
        }
        for output_format in formats
    ]

    selected_records = [
        {
            "record_id": item["record_id"],
            "record_type": item["record_type"],
            "verification_status": item["verification_status"],
            "privacy": item["privacy"],
            "matched_requirement_ids": item["matched_requirement_ids"],
            "match_classifications": item["match_classifications"],
        }
        for item in selected
    ]

    manifest = {
        "manifest_version": 2,
        "generation_version": GENERATION_VERSION,
        "job_id": job_id,
        "resume_profile": {
            "profile_id": resume_profile["profile_id"],
            "name": resume_profile["name"],
            "version": resume_profile["version"],
            "section_order": resume_profile["section_order"],
            "enabled_sections": resume_profile["enabled_sections"],
        },
        "generated_at": _now(),
        "source_match_report": selection.get("source_match_report"),
        "source_selection_file": str(
            _selection_path(
                project_root,
                job_id,
            ).relative_to(project_root)
        ),
        "selection_status": selection.get("status"),
        "match_report_reviewed": selection.get("match_report_reviewed"),
        # Retain these original fields for compatibility.
        "output_file": generated_files[0]["path"],
        "format": formats[0] if len(formats) == 1 else "multiple",
        # New fields describe every generated output.
        "formats": list(formats),
        "generated_files": generated_files,
        "selected_records": selected_records,
        "record_count": len(selected),
        "warnings": [
            f"{item['record_id']} is marked unverified."
            for item in selected
            if item["verification_status"] == "unverified"
        ],
        "content_inventory": _document_text_inventory(document),
    }

    _write_yaml(
        manifest_path,
        manifest,
        overwrite=overwrite,
    )

    return output_paths[formats[0]], manifest_path


def _build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Create approved, job-specific ResumeForge resumes."
    )

    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="ResumeForge workspace root (defaults to the current directory).",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    subparsers.add_parser(
        "profiles",
        help="List available resume profiles.",
    )

    draft_parser = subparsers.add_parser(
        "draft",
        help="Create a career-record selection draft for a job.",
    )
    draft_parser.add_argument("job_id")
    draft_parser.add_argument(
        "--overwrite",
        action="store_true",
    )

    show_parser = subparsers.add_parser(
        "show",
        help="Display a selection file.",
    )
    show_parser.add_argument("job_id")

    generate_parser = subparsers.add_parser(
        "generate",
        help="Generate approved resumes.",
    )
    generate_parser.add_argument("job_id")
    generate_parser.add_argument(
        "--overwrite",
        action="store_true",
    )
    generate_parser.add_argument(
        "--profile",
        default=DEFAULT_PROFILE_ID,
        help=(
            "Resume profile to use: usajobs, corporate, technical, or general (default: general)."
        ),
    )
    generate_parser.add_argument(
        "--format",
        dest="output_formats",
        action="append",
        choices=SUPPORTED_FORMATS,
        help=(
            "Output format. May be supplied more than once to generate "
            "multiple formats. Defaults to markdown."
        ),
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
        if args.command == "profiles":
            profiles = list_resume_profiles(args.root or Path.cwd())

            for profile in profiles:
                print(f"{profile['profile_id']}: {profile['name']} (version {profile['version']})")
                print(f"  {profile['description']}")

            return 0

        if args.command == "draft":
            path = create_selection_draft(
                args.root,
                args.job_id,
                overwrite=args.overwrite,
            )
            print(f"Selection draft created: {path}")
            print(
                "Review the match report, edit the selection YAML, "
                "and approve it before generation."
            )
            return 0

        if args.command == "show":
            selection = load_selection(
                args.root,
                args.job_id,
            )
            print(
                yaml.safe_dump(
                    selection,
                    sort_keys=False,
                    allow_unicode=True,
                )
            )
            return 0

        if args.command == "generate":
            requested_formats = args.output_formats or ["markdown"]

            resume_path, manifest_path = generate_resume(
                args.root,
                args.job_id,
                overwrite=args.overwrite,
                profile_id=args.profile,
                output_formats=requested_formats,
            )

            print(f"Resume generated: {resume_path}")
            if len(requested_formats) > 1:
                print("Additional formats generated: " + ", ".join(requested_formats[1:]))
            print(f"Manifest generated: {manifest_path}")
            return 0

        parser.error("Unknown command.")

    except ResumeGenerationError as exc:
        parser.exit(2, f"Error: {exc}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

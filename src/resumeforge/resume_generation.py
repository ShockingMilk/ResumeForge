"""
Multi-format resume generation from approved career-record selections.

The master career database is authoritative. This module consumes approved,
job-specific selections and resume profiles without modifying master
career records.

Resume content is assembled into a format-independent ResumeDocument.
Markdown, DOCX, and PDF renderers consume that same document model.

Every successful generation also preserves a fingerprinted bundle of the
exact workspace inputs used to create its output.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import platform
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import yaml

from resumeforge import __version__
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
    _require_verified_skills,
    _selection_path,
    create_selection_draft,
    load_selection,
)

GENERATION_VERSION = 3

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


def _sha256_bytes(content: bytes) -> str:
    """Return the SHA-256 digest of bytes."""

    return hashlib.sha256(content).hexdigest()


def _installed_version(distribution: str) -> str | None:
    """Return an installed package version, or None when unavailable."""

    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _generation_environment(
    formats: tuple[str, ...],
) -> dict:
    """Describe the software environment relevant to generation."""

    renderer_versions = {}

    if "docx" in formats:
        renderer_versions["python-docx"] = _installed_version("python-docx")

    if "pdf" in formats:
        renderer_versions["reportlab"] = _installed_version("reportlab")

    return {
        "resumeforge_version": __version__,
        "generation_version": GENERATION_VERSION,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "pyyaml_version": _installed_version("PyYAML"),
        "renderer_versions": renderer_versions,
    }


def _generation_input_directory(
    root: Path,
    job_id: str,
    generation_id: str,
) -> Path:
    return _output_directory(root, job_id) / "generation-inputs" / generation_id


def _relative_workspace_path(
    root: Path,
    path: Path,
) -> Path:
    """Resolve a source path and reject paths outside the workspace."""

    workspace = root.resolve()
    candidate = path if path.is_absolute() else workspace / path

    if candidate.is_symlink():
        raise ResumeGenerationError(f"Generation input cannot be a symbolic link: {candidate}")

    current = candidate.parent

    while current != workspace and workspace in current.parents:
        if current.is_symlink():
            raise ResumeGenerationError(
                f"Generation input path contains a symbolic link: {current}"
            )
        current = current.parent

    if workspace.is_symlink():
        raise ResumeGenerationError("Workspace root cannot be a symbolic link.")

    try:
        resolved = candidate.resolve(strict=True)
        relative = resolved.relative_to(workspace)
    except (OSError, ValueError) as exc:
        raise ResumeGenerationError(
            f"Generation input is missing or outside the workspace: {candidate}"
        ) from exc

    if not resolved.is_file():
        raise ResumeGenerationError(f"Generation input is not a regular file: {candidate}")

    return relative


def _collect_generation_inputs(
    root: Path,
    job_id: str,
    selected: list[dict],
    profile_path: Path,
) -> dict[str, Path]:
    """Collect the exact workspace files used or relevant to generation."""

    sources: dict[str, Path] = {}

    def add_file(path: Path, *, required: bool = False) -> None:
        if not path.exists():
            if required:
                raise ResumeGenerationError(f"Required generation input is missing: {path}")
            return

        relative = _relative_workspace_path(root, path)
        sources[relative.as_posix()] = path.resolve()

    def add_directory(directory: Path) -> None:
        if not directory.exists():
            return

        if directory.is_symlink():
            raise ResumeGenerationError(
                f"Generation input directory cannot be a symbolic link: {directory}"
            )

        if not directory.is_dir():
            return

        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ResumeGenerationError(f"Generation input cannot be a symbolic link: {path}")

            if path.is_file():
                add_file(path, required=True)

    # Preserve the exact selection used to approve the content.
    add_file(_selection_path(root, job_id), required=True)

    # Preserve the personal profile, when one was available.
    add_file(
        root / "data" / "personal" / "profile.yaml",
    )

    # Preserve the validated resume profile.
    add_file(profile_path, required=True)

    # Preserve the imported job posting and its source material.
    add_directory(root / "job-postings" / "incoming" / job_id)

    # Preserve the job analysis and matching decisions.
    workflow_files = (
        root / "job-postings" / "analyzed" / f"{job_id}.yaml",
        root / "job-postings" / "matches" / f"{job_id}.yaml",
        root / "job-postings" / "priorities" / f"{job_id}.yaml",
        root / "job-postings" / "tailoring" / f"{job_id}.yaml",
        root / "output" / "resumes" / job_id / "review-report.yaml",
    )

    for path in workflow_files:
        add_file(path)

    # Preserve the actual career-record files resolved by _approved_records.
    for item in selected:
        source_path = item.get("path")

        if not isinstance(source_path, Path):
            raise ResumeGenerationError(
                f"Selected record {item.get('record_id')} has no valid source path."
            )

        add_file(source_path, required=True)

    if not sources:
        raise ResumeGenerationError("No generation inputs were found to preserve.")

    return sources


def _create_generation_bundle(
    root: Path,
    job_id: str,
    selected: list[dict],
    profile_path: Path,
    formats: tuple[str, ...],
    generated_at: str,
) -> dict:
    """Preserve generation inputs and return their manifest reference."""

    generation_id = (
        "GEN-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    )

    bundle_directory = _generation_input_directory(
        root,
        job_id,
        generation_id,
    )

    sources = _collect_generation_inputs(
        root,
        job_id,
        selected,
        profile_path,
    )

    bundle_directory.parent.mkdir(parents=True, exist_ok=True)

    try:
        bundle_directory.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise ResumeGenerationError(f"Generation bundle already exists: {generation_id}") from exc

    entries = []

    try:
        inputs_directory = bundle_directory / "inputs"

        for source_name, source_path in sorted(sources.items()):
            relative_source = Path(source_name)
            destination = inputs_directory / relative_source
            destination.parent.mkdir(parents=True, exist_ok=True)

            # Read once, then fingerprint and preserve those exact bytes.
            content = source_path.read_bytes()
            digest = _sha256_bytes(content)

            destination.write_bytes(content)
            shutil.copystat(source_path, destination)

            entries.append(
                {
                    "source_path": source_name,
                    "path": (Path("inputs") / relative_source).as_posix(),
                    "sha256": digest,
                    "size_bytes": len(content),
                }
            )

        manifest = {
            "bundle_version": 1,
            "generation_id": generation_id,
            "job_id": job_id,
            "generated_at": generated_at,
            "environment": _generation_environment(formats),
            "selected_record_ids": [item["record_id"] for item in selected],
            "input_count": len(entries),
            "inputs": entries,
            "integrity": {
                "algorithm": "sha256",
                "scope": (
                    "Each preserved input is fingerprinted by its "
                    "workspace-relative source path, byte size, "
                    "and SHA-256 digest."
                ),
            },
        }

        manifest_path = bundle_directory / "manifest.yaml"
        manifest_bytes = yaml.safe_dump(
            manifest,
            sort_keys=False,
            allow_unicode=True,
        ).encode("utf-8")

        manifest_path.write_bytes(manifest_bytes)

        relative_directory = bundle_directory.relative_to(root).as_posix()
        relative_manifest = manifest_path.relative_to(root).as_posix()

        return {
            "generation_id": generation_id,
            "directory": relative_directory,
            "manifest": relative_manifest,
            "manifest_sha256": _sha256_bytes(manifest_bytes),
            "input_count": len(entries),
        }

    except Exception:
        shutil.rmtree(bundle_directory, ignore_errors=True)
        raise


def generate_resume(
    root: str | Path | None,
    job_id: str,
    overwrite: bool = False,
    profile_id: str = DEFAULT_PROFILE_ID,
    output_formats: tuple[str, ...] | list[str] = ("markdown",),
) -> tuple[Path, Path]:
    """Generate approved resumes and preserve their exact generation inputs.

    The default remains Markdown for compatibility with existing callers.

    The returned resume path is the first requested output. The generation
    manifest records every generated file and references an immutable
    generation-input bundle.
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
    _require_verified_skills(selected)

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

    generated_at = _now()

    output_directory.mkdir(parents=True, exist_ok=True)

    # Preserve inputs before writing the generation manifest. Every successful
    # manifest will therefore reference a completed bundle.
    generation_bundle = _create_generation_bundle(
        project_root,
        job_id,
        selected,
        project_root / "config" / "resume_profiles" / f"{profile_id}.yaml",
        formats,
        generated_at,
    )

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

    environment = _generation_environment(formats)

    manifest = {
        "manifest_version": 3,
        "generation_version": GENERATION_VERSION,
        "job_id": job_id,
        "resume_profile": {
            "profile_id": resume_profile["profile_id"],
            "name": resume_profile["name"],
            "version": resume_profile["version"],
            "section_order": resume_profile["section_order"],
            "enabled_sections": resume_profile["enabled_sections"],
        },
        "generated_at": generated_at,
        "source_match_report": selection.get("source_match_report"),
        "source_selection_file": str(
            _selection_path(
                project_root,
                job_id,
            ).relative_to(project_root)
        ),
        "selection_status": selection.get("status"),
        "match_report_reviewed": selection.get("match_report_reviewed"),
        "generation_bundle": generation_bundle,
        "environment": environment,
        # Retain these original fields for compatibility.
        "output_file": generated_files[0]["path"],
        "format": formats[0] if len(formats) == 1 else "multiple",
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
        prog=prog, description="Create approved, job-specific ResumeForge resumes."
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
            print(f"Generation inputs preserved: {manifest_path.parent / 'generation-inputs'}")
            return 0

        parser.error("Unknown command.")

    except ResumeGenerationError as exc:
        parser.exit(2, f"Error: {exc}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

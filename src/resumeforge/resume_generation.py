"""
Approved-content selection and multi-format resume generation.

The master career database is authoritative. This module reads career records
and matching reports, then writes job-specific selection and output files.
It never modifies master career records.

Resume content is assembled into a format-independent ResumeDocument.
Markdown, DOCX, and PDF renderers consume that same document model.
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from resumeforge.document_renderers import (
    SUPPORTED_FORMATS,
    DocumentRenderError,
    render_document,
)
from resumeforge.record_store import load_records
from resumeforge.resume_document import (
    BulletList,
    Heading,
    Paragraph,
    ResumeDocument,
    ResumeSection,
    _document_text_inventory,
)
from resumeforge.resume_profiles import (
    DEFAULT_PROFILE_ID,
    SECTION_HEADINGS,
    ResumeProfileError,
    list_resume_profiles,
    load_resume_profile,
)

GENERATION_VERSION = 2
SELECTION_VERSION = 1

RECORD_TYPES = {
    "employment",
    "achievement",
    "education",
    "certification",
    "skill",
    "project",
    "volunteer",
}

DECISIONS = {"pending", "include", "exclude"}

FORMAT_EXTENSIONS = {
    "markdown": ".md",
    "docx": ".docx",
    "pdf": ".pdf",
}


class ResumeGenerationError(Exception):
    """Raised when resume selection or generation cannot proceed."""


def _project_root(root: str | Path | None) -> Path:
    """Resolve the workspace root without requiring a specific CLI context."""

    return Path(root).expanduser().resolve() if root is not None else Path.cwd().resolve()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ResumeGenerationError(f"File not found: {path}")

    try:
        with path.open("r", encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ResumeGenerationError(f"Could not read YAML file {path}: {exc}") from exc

    if not isinstance(document, dict):
        raise ResumeGenerationError(f"Expected a YAML mapping in {path}")

    return document


def _write_yaml(
    path: Path,
    document: dict[str, Any],
    overwrite: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise ResumeGenerationError(
            f"Refusing to overwrite existing file: {path}. "
            "Use --overwrite only when you intend to replace it."
        )

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    try:
        with temporary_path.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                document,
                handle,
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            )

        temporary_path.replace(path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise ResumeGenerationError(f"Could not write {path}: {exc}") from exc


def _write_bytes(
    path: Path,
    content: bytes,
) -> None:
    """Write output bytes through a temporary file before replacing the target."""

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise ResumeGenerationError(f"Could not write output file {path}: {exc}") from exc


def _selection_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "selections" / f"{job_id}.yaml"


def _match_report_path(root: Path, job_id: str) -> Path:
    return root / "job-postings" / "matches" / f"{job_id}.yaml"


def _output_directory(root: Path, job_id: str) -> Path:
    return root / "output" / "resumes" / job_id


def _record_title(record_type: str, record: dict[str, Any]) -> str:
    """Return a concise display title without changing the source record."""

    if record_type == "employment":
        title = record.get("job_title", "Untitled position")
        employer = record.get("employer")
        return f"{title} — {employer}" if employer else str(title)

    if record_type == "education":
        credential = record.get("credential", "Education")
        institution = record.get("institution")
        return f"{credential} — {institution}" if institution else str(credential)

    if record_type == "volunteer":
        role = record.get("role", "Volunteer")
        organization = record.get("organization")
        return f"{role} — {organization}" if organization else str(role)

    for field in ("title", "name"):
        value = record.get(field)
        if value:
            return str(value)

    return f"Untitled {record_type} record"


def _load_career_records(root: Path) -> dict[str, dict[str, Any]]:
    """Load eligible career records, excluding evidence and restricted data."""

    records: dict[str, dict[str, Any]] = {}

    try:
        stored_records = load_records(root)
    except (OSError, ValueError) as exc:
        raise ResumeGenerationError(f"Could not load career records: {exc}") from exc

    for record_type, path, record in stored_records:
        if record_type not in RECORD_TYPES:
            continue

        record_id = record.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            continue

        privacy = record.get("privacy", "private")
        if privacy == "restricted":
            continue

        records[record_id] = {
            "record_id": record_id,
            "record_type": record_type,
            "title": _record_title(record_type, record),
            "verification_status": record.get(
                "verification_status",
                "unverified",
            ),
            "privacy": privacy,
            "path": path,
            "record": record,
        }

    return records


def _matching_information(
    report: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Index matching information by career record ID."""

    information: dict[str, dict[str, Any]] = {}

    requirements = report.get("requirements", [])
    if not isinstance(requirements, list):
        raise ResumeGenerationError("Match report requirements must be a list.")

    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue

        requirement_id = requirement.get("requirement_id")
        requirement_classification = requirement.get("match_classification") or requirement.get(
            "classification"
        )

        matches = requirement.get("matches", [])
        if not isinstance(matches, list):
            continue

        for match in matches:
            if not isinstance(match, dict):
                continue

            record_id = match.get("record_id")
            if not isinstance(record_id, str):
                continue

            item = information.setdefault(
                record_id,
                {
                    "matched_requirement_ids": [],
                    "match_classifications": [],
                    "match_scores": [],
                },
            )

            if requirement_id and requirement_id not in item["matched_requirement_ids"]:
                item["matched_requirement_ids"].append(requirement_id)

            classification = (
                match.get("match_classification")
                or match.get("classification")
                or requirement_classification
            )

            if classification and classification not in item["match_classifications"]:
                item["match_classifications"].append(classification)

            score = match.get("match_score", match.get("score"))
            if isinstance(score, (int, float)):
                item["match_scores"].append(score)

    return information


def create_selection_draft(
    root: str | Path | None,
    job_id: str,
    overwrite: bool = False,
) -> Path:
    """Create a user-editable selection draft for a job."""

    project_root = _project_root(root)
    report_path = _match_report_path(project_root, job_id)
    report = _load_yaml(report_path)

    if report.get("job_id") != job_id:
        raise ResumeGenerationError("The match report job_id does not match the requested job.")

    if not isinstance(report.get("requirements"), list):
        raise ResumeGenerationError("Match report has no valid requirements list.")

    career_records = _load_career_records(project_root)
    matching_info = _matching_information(report)

    selection_records = []

    for record_id, item in sorted(career_records.items()):
        match_info = matching_info.get(
            record_id,
            {
                "matched_requirement_ids": [],
                "match_classifications": [],
                "match_scores": [],
            },
        )

        selection_records.append(
            {
                "record_id": record_id,
                "record_type": item["record_type"],
                "title": item["title"],
                "verification_status": item["verification_status"],
                "privacy": item["privacy"],
                "decision": "pending",
                "matched_requirement_ids": match_info["matched_requirement_ids"],
                "match_classifications": match_info["match_classifications"],
                "match_scores": match_info["match_scores"],
                "user_notes": "",
            }
        )

    posting = report.get("posting", {})
    if not isinstance(posting, dict):
        posting = {}

    selection = {
        "selection_version": SELECTION_VERSION,
        "job_id": job_id,
        "created_at": _now(),
        "status": "draft",
        "match_report_reviewed": False,
        "posting": {
            "title": posting.get("title", ""),
            "company": posting.get("company", ""),
        },
        "source_match_report": str(report_path.relative_to(project_root)),
        "records": selection_records,
        "instructions": (
            "Review the Phase 4 match report and set "
            "match_report_reviewed to true. Review every career record "
            "and set its decision to include or exclude. When finished, "
            "set status to approved. Do not edit master career records "
            "from this file."
        ),
    }

    path = _selection_path(project_root, job_id)
    _write_yaml(path, selection, overwrite=overwrite)
    return path


def load_selection(root: Path, job_id: str) -> dict[str, Any]:
    """Load a selection file and verify its job ID."""

    path = _selection_path(root, job_id)

    if not path.is_file():
        raise ResumeGenerationError(f"Selection file not found for job: {job_id}")

    selection = _load_yaml(path)

    if not isinstance(selection, dict):
        raise ResumeGenerationError(f"Invalid selection document for job: {job_id}")

    stored_job_id = selection.get("job_id")

    if stored_job_id != job_id:
        raise ResumeGenerationError(
            f"Selection job_id mismatch: expected '{job_id}', found '{stored_job_id}'."
        )

    return selection


def _approved_records(
    root: Path,
    selection: dict[str, Any],
) -> list[dict[str, Any]]:
    """Validate approval and resolve selected IDs against current records."""

    if selection.get("status") != "approved":
        raise ResumeGenerationError(
            "Selection is not approved. Review the selection YAML and set "
            "status: approved when finished."
        )

    if selection.get("match_report_reviewed") is not True:
        raise ResumeGenerationError(
            "The Phase 4 match report has not been marked as reviewed. "
            "Review the match report, then set match_report_reviewed: true."
        )

    career_records = _load_career_records(root)
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    selection_records = selection.get("records")
    if not isinstance(selection_records, list):
        raise ResumeGenerationError("Selection records must be a list.")

    for item in selection_records:
        if not isinstance(item, dict):
            raise ResumeGenerationError("Each selection record must be a mapping.")

        record_id = item.get("record_id")
        decision = item.get("decision")

        if not isinstance(record_id, str) or not record_id:
            raise ResumeGenerationError("A selection record has no record_id.")

        if record_id in seen_ids:
            raise ResumeGenerationError(f"Duplicate record in selection: {record_id}")
        seen_ids.add(record_id)

        if decision not in DECISIONS:
            raise ResumeGenerationError(f"Invalid decision for {record_id}: {decision!r}")

        if decision == "pending":
            raise ResumeGenerationError(f"Record {record_id} still has a pending decision.")

        if decision == "exclude":
            continue

        if record_id not in career_records:
            raise ResumeGenerationError(f"Selected career record no longer exists: {record_id}")

        current = career_records[record_id]

        if item.get("record_type") != current["record_type"]:
            raise ResumeGenerationError(
                f"Record type changed for {record_id}; recreate the selection."
            )

        selected.append(
            {
                **current,
                "matched_requirement_ids": item.get(
                    "matched_requirement_ids",
                    [],
                ),
                "match_classifications": item.get(
                    "match_classifications",
                    [],
                ),
                "user_notes": item.get("user_notes", ""),
            }
        )

    if not selected:
        raise ResumeGenerationError("No career records have been approved for inclusion.")

    return selected


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value).strip()


def _normalize_text(value: Any) -> str:
    """Normalize multiline text without changing its factual content."""

    return _text(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def _list_values(values: Any) -> tuple[str, ...]:
    """Return non-empty text values from a list-like career field."""

    if not isinstance(values, list):
        return ()

    return tuple(normalized for value in values if (normalized := _normalize_text(value)))


def _sort_by_date(
    records: list[dict[str, Any]],
    field: str,
) -> list[dict[str, Any]]:
    """Sort newest dated records first, placing undated records last."""

    return sorted(
        records,
        key=lambda item: (
            bool(_text(item["record"].get(field))),
            _text(item["record"].get(field)),
        ),
        reverse=True,
    )


def _render_contact(profile: dict[str, Any]) -> tuple[str, ...]:
    """Extract configured contact fields in a consistent display order."""

    contact = profile.get("contact", {})
    if not isinstance(contact, dict):
        return ()

    values = (
        _text(contact.get("email")),
        _text(contact.get("phone")),
        _text(contact.get("location")),
        _text(contact.get("website")),
        _text(contact.get("linkedin")),
    )

    return tuple(value for value in values if value)


def _apply_profile_section_order(
    markdown: str,
    resume_profile: dict[str, Any],
) -> str:
    """Reorder rendered Markdown sections using a validated profile.

    Retained for compatibility with existing callers and tests.
    New generation code applies section ordering to ResumeDocument instead.
    """

    heading_to_id = {
        f"## {heading}": section_id for section_id, heading in SECTION_HEADINGS.items()
    }

    lines = markdown.splitlines()
    preamble: list[str] = []
    sections: dict[str, list[str]] = {}
    current_section: str | None = None

    for line in lines:
        if line.startswith("## "):
            section_id = heading_to_id.get(line)

            if section_id is None:
                raise ResumeGenerationError(f"Renderer produced an unknown section heading: {line}")

            if section_id in sections:
                raise ResumeGenerationError(f"Renderer produced duplicate section: {section_id}")

            current_section = section_id
            sections[current_section] = [line]
            continue

        if current_section is None:
            preamble.append(line)
        else:
            sections[current_section].append(line)

    enabled_sections = set(resume_profile["enabled_sections"])
    disabled_with_content = set(sections) - enabled_sections

    if disabled_with_content:
        headings = [SECTION_HEADINGS[section_id] for section_id in sorted(disabled_with_content)]

        raise ResumeGenerationError(
            "The selected resume profile disables sections containing "
            "approved content: "
            + ", ".join(headings)
            + ". Enable those sections in the profile before generating."
        )

    ordered_sections: list[list[str]] = []

    for section_id in resume_profile["section_order"]:
        if section_id not in enabled_sections:
            continue

        section_lines = sections.get(section_id)

        if section_lines:
            ordered_sections.append(section_lines)

    result = preamble

    for section_lines in ordered_sections:
        if result and result[-1] != "":
            result.append("")

        result.extend(section_lines)

    return "\n".join(result).rstrip() + "\n"


def _build_resume_sections(
    profile: dict[str, Any],
    selected: list[dict[str, Any]],
) -> dict[str, ResumeSection]:
    """Build populated semantic sections from approved career records."""

    sections: dict[str, ResumeSection] = {}

    def add_section(section_id: str, blocks: list[Any]) -> None:
        if blocks:
            sections[section_id] = ResumeSection(
                section_id=section_id,
                title=SECTION_HEADINGS[section_id],
                blocks=tuple(blocks),
            )

    summary = _normalize_text(profile.get("professional_summary") or profile.get("summary"))
    if summary:
        add_section(
            "professional_summary",
            [Paragraph(summary)],
        )

    by_type: dict[str, list[dict[str, Any]]] = {record_type: [] for record_type in RECORD_TYPES}

    for item in selected:
        by_type[item["record_type"]].append(item)

    # Skills
    skill_items: list[str] = []

    for item in sorted(
        by_type["skill"],
        key=lambda value: _text(value["record"].get("name")).casefold(),
    ):
        record = item["record"]
        name = _normalize_text(record.get("name"))
        proficiency = _normalize_text(record.get("proficiency"))

        if name:
            suffix = f" — {proficiency}" if proficiency else ""
            skill_items.append(f"{name}{suffix}")

    if skill_items:
        add_section(
            "skills",
            [BulletList(tuple(skill_items))],
        )

    # Associate achievements with selected employment records when possible.
    achievements_by_employment: dict[str, list[dict[str, Any]]] = {}
    standalone_achievements: list[dict[str, Any]] = []

    selected_employment_ids = {item["record_id"] for item in by_type["employment"]}

    for item in by_type["achievement"]:
        related_id = item["record"].get("related_employment_id")

        if related_id and str(related_id) in selected_employment_ids:
            achievements_by_employment.setdefault(
                str(related_id),
                [],
            ).append(item)
        else:
            standalone_achievements.append(item)

    # Professional experience
    employment_blocks: list[Any] = []

    employment = _sort_by_date(
        by_type["employment"],
        "start_date",
    )

    for item in employment:
        record = item["record"]
        title = _normalize_text(record.get("job_title"))
        employer = _normalize_text(record.get("employer"))

        heading = " — ".join(value for value in (title, employer) if value)
        if heading:
            employment_blocks.append(Heading(heading))

        dates = " – ".join(
            value
            for value in (
                _text(record.get("start_date")),
                _text(record.get("end_date")) or ("Present" if record.get("current") else ""),
            )
            if value
        )

        location = _normalize_text(record.get("location"))
        metadata = " | ".join(value for value in (dates, location) if value)

        if metadata:
            employment_blocks.append(Paragraph(metadata, style="emphasis"))

        description = _normalize_text(record.get("description"))
        if description:
            employment_blocks.append(Paragraph(description))

        responsibilities = _list_values(record.get("responsibilities"))
        if responsibilities:
            employment_blocks.append(BulletList(responsibilities))

        related_bullets: list[str] = []

        for achievement in achievements_by_employment.get(
            item["record_id"],
            [],
        ):
            achievement_record = achievement["record"]
            achievement_summary = _normalize_text(achievement_record.get("summary"))

            if achievement_summary:
                related_bullets.append(achievement_summary)

            related_bullets.extend(_list_values(achievement_record.get("outcomes")))

        if related_bullets:
            employment_blocks.append(BulletList(tuple(related_bullets)))

    add_section(
        "professional_experience",
        employment_blocks,
    )

    # Standalone achievements
    achievement_blocks: list[Any] = []

    for item in standalone_achievements:
        record = item["record"]
        title = _normalize_text(record.get("title"))
        summary_text = _normalize_text(record.get("summary"))

        if title:
            achievement_blocks.append(Heading(title))

        if summary_text:
            achievement_blocks.append(Paragraph(summary_text))

        outcomes = _list_values(record.get("outcomes"))
        if outcomes:
            achievement_blocks.append(BulletList(outcomes))

    add_section(
        "selected_achievements",
        achievement_blocks,
    )

    # Projects
    project_blocks: list[Any] = []

    projects = _sort_by_date(
        by_type["project"],
        "start_date",
    )

    for item in projects:
        record = item["record"]
        name = _normalize_text(record.get("name"))

        if name:
            project_blocks.append(Heading(name))

        role = _normalize_text(record.get("role"))
        dates = " – ".join(
            value
            for value in (
                _text(record.get("start_date")),
                _text(record.get("end_date")),
            )
            if value
        )

        metadata = " | ".join(value for value in (role, dates) if value)
        if metadata:
            project_blocks.append(Paragraph(metadata, style="emphasis"))

        summary_text = _normalize_text(record.get("summary"))
        if summary_text:
            project_blocks.append(Paragraph(summary_text))

        technologies = _list_values(record.get("technologies"))
        if technologies:
            project_blocks.append(
                Paragraph(
                    "Technologies: " + ", ".join(technologies),
                    style="label",
                )
            )

        outcomes = _list_values(record.get("outcomes"))
        if outcomes:
            project_blocks.append(BulletList(outcomes))

    add_section(
        "projects",
        project_blocks,
    )

    # Education
    education_blocks: list[Any] = []

    education = _sort_by_date(
        by_type["education"],
        "end_date",
    )

    for item in education:
        record = item["record"]
        credential = _normalize_text(record.get("credential"))
        institution = _normalize_text(record.get("institution"))

        heading = " — ".join(value for value in (credential, institution) if value)

        if heading:
            education_blocks.append(Heading(heading))

        field = _normalize_text(record.get("field_of_study"))
        dates = " – ".join(
            value
            for value in (
                _text(record.get("start_date")),
                _text(record.get("end_date")),
            )
            if value
        )

        metadata = " | ".join(value for value in (field, dates) if value)
        if metadata:
            education_blocks.append(Paragraph(metadata, style="emphasis"))

        description = _normalize_text(record.get("description"))
        if description:
            education_blocks.append(Paragraph(description))

    add_section(
        "education",
        education_blocks,
    )

    # Certifications
    certification_items: list[str] = []

    for item in by_type["certification"]:
        record = item["record"]
        name = _normalize_text(record.get("name"))
        issuer = _normalize_text(record.get("issuer"))

        line = " — ".join(value for value in (name, issuer) if value)
        if line:
            certification_items.append(line)

    if certification_items:
        add_section(
            "certifications",
            [BulletList(tuple(certification_items))],
        )

    # Volunteer experience
    volunteer_blocks: list[Any] = []

    volunteer = _sort_by_date(
        by_type["volunteer"],
        "start_date",
    )

    for item in volunteer:
        record = item["record"]
        role = _normalize_text(record.get("role"))
        organization = _normalize_text(record.get("organization"))

        heading = " — ".join(value for value in (role, organization) if value)

        if heading:
            volunteer_blocks.append(Heading(heading))

        description = _normalize_text(record.get("description"))
        if description:
            volunteer_blocks.append(Paragraph(description))

        responsibilities = _list_values(record.get("responsibilities"))
        if responsibilities:
            volunteer_blocks.append(BulletList(responsibilities))

    add_section(
        "volunteer_experience",
        volunteer_blocks,
    )

    return sections


def _build_resume_document(
    profile: dict[str, Any],
    posting: dict[str, Any],
    selected: list[dict[str, Any]],
    resume_profile: dict[str, Any],
) -> ResumeDocument:
    """Build a format-independent document using approved content."""

    display_name = (
        _text(profile.get("display_name"))
        or _text(profile.get("full_name"))
        or _text(profile.get("name"))
        or "Name not configured"
    )

    job_title = _text(posting.get("title"))
    company = _text(posting.get("company"))
    target = " — ".join(value for value in (job_title, company) if value)

    sections_by_id = _build_resume_sections(
        profile,
        selected,
    )

    enabled_sections = set(resume_profile["enabled_sections"])
    disabled_with_content = set(sections_by_id) - enabled_sections

    if disabled_with_content:
        headings = [SECTION_HEADINGS[section_id] for section_id in sorted(disabled_with_content)]

        raise ResumeGenerationError(
            "The selected resume profile disables sections containing "
            "approved content: "
            + ", ".join(headings)
            + ". Enable those sections in the profile before generating."
        )

    ordered_sections = tuple(
        sections_by_id[section_id]
        for section_id in resume_profile["section_order"]
        if section_id in enabled_sections and section_id in sections_by_id
    )

    return ResumeDocument(
        title=display_name,
        contact=_render_contact(profile),
        target=target,
        sections=ordered_sections,
    )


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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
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


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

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

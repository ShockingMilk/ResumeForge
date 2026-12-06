"""Build format-independent resume documents from approved content."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from resumeforge.resume_document import (
    BulletList,
    Heading,
    Paragraph,
    ResumeDocument,
    ResumeSection,
)
from resumeforge.resume_errors import ResumeGenerationError
from resumeforge.resume_profiles import SECTION_HEADINGS

RECORD_TYPES = {
    "employment",
    "achievement",
    "education",
    "certification",
    "skill",
    "project",
    "volunteer",
}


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

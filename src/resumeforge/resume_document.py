"""Shared, format-independent model for generated resumes.

Career records and approved selections are converted into this document model.
Output renderers consume the model without modifying its content.

This module intentionally has no dependency on document-generation libraries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeAlias

ParagraphStyle = Literal["normal", "emphasis", "label"]


@dataclass(frozen=True, slots=True)
class Paragraph:
    """A block of plain-text content."""

    text: str
    style: ParagraphStyle = "normal"

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Paragraph text must be a string.")

        if self.style not in {"normal", "emphasis", "label"}:
            raise ValueError(f"Unsupported paragraph style: {self.style!r}")


@dataclass(frozen=True, slots=True)
class Heading:
    """A subordinate heading inside a resume section."""

    text: str
    level: int = 3

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Heading text must be a string.")

        if self.level not in {3, 4}:
            raise ValueError("Resume subheadings must use level 3 or 4.")


@dataclass(frozen=True, slots=True)
class BulletList:
    """A list of plain-text bullet items."""

    items: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple):
            raise TypeError("BulletList items must be a tuple.")

        if any(not isinstance(item, str) for item in self.items):
            raise TypeError("Every bullet item must be a string.")


ResumeBlock: TypeAlias = Paragraph | Heading | BulletList


@dataclass(frozen=True, slots=True)
class ResumeSection:
    """A named resume section containing ordered content blocks."""

    section_id: str
    title: str
    blocks: tuple[ResumeBlock, ...]

    def __post_init__(self) -> None:
        if not self.section_id.strip():
            raise ValueError("Resume section ID cannot be empty.")

        if not self.title.strip():
            raise ValueError("Resume section title cannot be empty.")

        if not isinstance(self.blocks, tuple):
            raise TypeError("Resume section blocks must be a tuple.")

        if not all(isinstance(block, (Paragraph, Heading, BulletList)) for block in self.blocks):
            raise TypeError("Resume sections contain an unsupported block type.")


@dataclass(frozen=True, slots=True)
class ResumeDocument:
    """Complete resume content, independent of its eventual file format."""

    title: str
    contact: tuple[str, ...] = ()
    target: str = ""
    sections: tuple[ResumeSection, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Resume document title cannot be empty.")

        if not isinstance(self.contact, tuple):
            raise TypeError("Resume contact details must be a tuple.")

        if any(not isinstance(value, str) for value in self.contact):
            raise TypeError("Every contact detail must be a string.")

        if not isinstance(self.target, str):
            raise TypeError("Resume target must be a string.")

        if not isinstance(self.sections, tuple):
            raise TypeError("Resume sections must be a tuple.")

        if not all(isinstance(section, ResumeSection) for section in self.sections):
            raise TypeError("Resume document contains an unsupported section type.")

        section_ids = [section.section_id for section in self.sections]

        if len(section_ids) != len(set(section_ids)):
            raise ValueError("Resume document contains duplicate section IDs.")


def _escape_markdown_text(value: str) -> str:
    """Escape Markdown syntax in plain-text career content."""

    escaped = value.replace("\\", "\\\\")
    for character in ("*", "_", "`", "[", "]", "<", ">", "|"):
        escaped = escaped.replace(character, f"\\{character}")

    return escaped


def _render_paragraph(paragraph: Paragraph) -> list[str]:
    """Render one paragraph while preserving its semantic style."""

    lines = paragraph.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    rendered = [_escape_markdown_text(line) for line in lines]

    if paragraph.style == "emphasis":
        return [f"*{line}*" if line else "" for line in rendered]

    if paragraph.style == "label":
        return [f"**{line}**" if line else "" for line in rendered]

    return rendered


def render_markdown_document(document: ResumeDocument) -> str:
    """Render a ResumeDocument as Markdown."""

    lines = [f"# {_escape_markdown_text(document.title)}", ""]

    contact = [value.strip() for value in document.contact if value.strip()]
    if contact:
        lines.extend([" | ".join(_escape_markdown_text(value) for value in contact), ""])

    target = document.target.strip()
    if target:
        lines.extend(
            [
                f"*Tailored for: {_escape_markdown_text(target)}*",
                "",
            ]
        )

    for section in document.sections:
        lines.extend([f"## {_escape_markdown_text(section.title)}", ""])

        for block in section.blocks:
            if isinstance(block, Paragraph):
                lines.extend(_render_paragraph(block))
                lines.append("")

            elif isinstance(block, Heading):
                heading = "#" * block.level
                lines.extend([f"{heading} {_escape_markdown_text(block.text)}", ""])

            elif isinstance(block, BulletList):
                for item in block.items:
                    if item.strip():
                        lines.append(f"- {_escape_markdown_text(item)}")

                lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def document_text_inventory(document: ResumeDocument) -> list[str]:
    """Return the plain-text fragments included in a generated document.

    This inventory is stored in the private generation manifest so later
    reviews can check for missing content without relying on mutable source
    career records.
    """

    inventory = [
        document.title,
        *document.contact,
        document.target,
    ]

    for section in document.sections:
        for block in section.blocks:
            if isinstance(block, Paragraph):
                inventory.append(block.text)

            elif isinstance(block, Heading):
                inventory.append(block.text)

            elif isinstance(block, BulletList):
                inventory.extend(block.items)

    return [value.strip() for value in inventory if isinstance(value, str) and value.strip()]


def _document_text_inventory(document: ResumeDocument) -> list[str]:
    """Collect authored text from the exact document model being rendered.

    This inventory is a quality-review aid. It does not claim that text is
    factually accurate; it lets the review service check that rendered files
    contain the expected document content.
    """

    inventory: list[str] = [document.title]
    inventory.extend(document.contact)

    if document.target:
        inventory.append(f"Tailored for: {document.target}")

    for section in document.sections:
        inventory.append(section.title)

        for block in section.blocks:
            if isinstance(block, (Paragraph, Heading)):
                inventory.append(block.text)
            elif isinstance(block, BulletList):
                inventory.extend(block.items)

    result: list[str] = []
    seen: set[str] = set()

    for value in inventory:
        normalized = " ".join(value.split())

        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)

    return result

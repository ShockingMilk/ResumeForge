"""Tests for ResumeForge document format renderers."""

from __future__ import annotations

from io import BytesIO

import pytest

from resumeforge.document_renderers import (
    DocumentRenderError,
    render_document,
    render_docx,
    render_markdown,
    render_pdf,
)
from resumeforge.resume_document import (
    BulletList,
    Heading,
    Paragraph,
    ResumeDocument,
    ResumeSection,
)


@pytest.fixture
def sample_document() -> ResumeDocument:
    """Provide a representative resume document."""

    return ResumeDocument(
        title="Alex Morgan",
        contact=(
            "alex@example.com",
            "555-0100",
            "Denver, CO",
            "example.com",
        ),
        target="Systems Administrator — Example Company",
        sections=(
            ResumeSection(
                section_id="professional_summary",
                title="Professional Summary",
                blocks=(
                    Paragraph(
                        "IT professional with experience supporting "
                        "enterprise systems and infrastructure."
                    ),
                ),
            ),
            ResumeSection(
                section_id="skills",
                title="Skills",
                blocks=(
                    BulletList(
                        (
                            "Windows Server",
                            "Linux administration",
                            "Network troubleshooting",
                        )
                    ),
                ),
            ),
            ResumeSection(
                section_id="professional_experience",
                title="Professional Experience",
                blocks=(
                    Heading("Systems Administrator — Example Organization"),
                    Paragraph(
                        "January 2022 – Present | Denver, CO",
                        style="emphasis",
                    ),
                    Paragraph("Supported systems and infrastructure across multiple environments."),
                    BulletList(
                        (
                            "Maintained server infrastructure.",
                            "Resolved technical support issues.",
                            "Documented operational procedures.",
                        )
                    ),
                ),
            ),
            ResumeSection(
                section_id="certifications",
                title="Certifications",
                blocks=(
                    Paragraph(
                        "Example Certification — Example Issuer",
                        style="label",
                    ),
                ),
            ),
        ),
    )


def test_render_markdown_returns_utf8_bytes(sample_document: ResumeDocument) -> None:
    result = render_markdown(sample_document)

    assert isinstance(result, bytes)
    assert result.decode("utf-8").startswith("# Alex Morgan\n")


def test_markdown_preserves_document_content(sample_document: ResumeDocument) -> None:
    markdown = render_markdown(sample_document).decode("utf-8")

    expected_content = (
        "Alex Morgan",
        "alex@example.com",
        "Systems Administrator — Example Company",
        "Professional Summary",
        "enterprise systems and infrastructure.",
        "Windows Server",
        "Linux administration",
        "Systems Administrator — Example Organization",
        "Maintained server infrastructure.",
        "Example Certification — Example Issuer",
    )

    for value in expected_content:
        assert value in markdown


def test_markdown_preserves_section_order(sample_document: ResumeDocument) -> None:
    markdown = render_markdown(sample_document).decode("utf-8")

    positions = [
        markdown.index("## Professional Summary"),
        markdown.index("## Skills"),
        markdown.index("## Professional Experience"),
        markdown.index("## Certifications"),
    ]

    assert positions == sorted(positions)


def test_markdown_preserves_paragraph_styles(sample_document: ResumeDocument) -> None:
    markdown = render_markdown(sample_document).decode("utf-8")

    assert "*January 2022 – Present \\| Denver, CO*" in markdown
    assert "**Example Certification — Example Issuer**" in markdown


def test_markdown_preserves_bullet_lists(sample_document: ResumeDocument) -> None:
    markdown = render_markdown(sample_document).decode("utf-8")

    assert "- Windows Server" in markdown
    assert "- Linux administration" in markdown
    assert "- Maintained server infrastructure." in markdown


def test_render_document_dispatches_markdown(sample_document: ResumeDocument) -> None:
    assert render_document(sample_document, "markdown") == render_markdown(sample_document)


def test_render_document_rejects_unsupported_format(
    sample_document: ResumeDocument,
) -> None:
    with pytest.raises(DocumentRenderError, match="Unsupported resume format"):
        render_document(sample_document, "html")


def test_docx_preserves_document_content(sample_document: ResumeDocument) -> None:
    pytest.importorskip("docx")
    from docx import Document

    result = render_docx(sample_document)
    word_document = Document(BytesIO(result))
    text = "\n".join(paragraph.text for paragraph in word_document.paragraphs)

    expected_content = (
        "Alex Morgan",
        "alex@example.com",
        "Systems Administrator — Example Company",
        "Professional Summary",
        "enterprise systems and infrastructure.",
        "Windows Server",
        "Linux administration",
        "Systems Administrator — Example Organization",
        "Maintained server infrastructure.",
        "Example Certification — Example Issuer",
    )

    for value in expected_content:
        assert value in text


def test_docx_uses_editable_heading_styles(sample_document: ResumeDocument) -> None:
    pytest.importorskip("docx")
    from docx import Document

    word_document = Document(BytesIO(render_docx(sample_document)))
    styles_by_text = {
        paragraph.text: paragraph.style.name for paragraph in word_document.paragraphs
    }

    assert styles_by_text["Alex Morgan"] == "Title"
    assert styles_by_text["Professional Summary"] == "Heading 1"
    assert styles_by_text["Systems Administrator — Example Organization"] == "Heading 2"


def test_docx_uses_bullet_paragraphs(sample_document: ResumeDocument) -> None:
    pytest.importorskip("docx")
    from docx import Document

    word_document = Document(BytesIO(render_docx(sample_document)))

    bullet_paragraphs = [
        paragraph.text
        for paragraph in word_document.paragraphs
        if paragraph.style.name == "List Bullet"
    ]

    assert "Windows Server" in bullet_paragraphs
    assert "Maintained server infrastructure." in bullet_paragraphs


def test_docx_is_a_valid_word_document(sample_document: ResumeDocument) -> None:
    pytest.importorskip("docx")

    result = render_docx(sample_document)

    assert result.startswith(b"PK")
    assert len(result) > 1000


def test_pdf_preserves_document_content(sample_document: ResumeDocument) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")

    result = render_pdf(sample_document)
    reader = pypdf.PdfReader(BytesIO(result))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    expected_content = (
        "Alex Morgan",
        "alex@example.com",
        "Systems Administrator",
        "Professional Summary",
        "enterprise systems and infrastructure.",
        "Windows Server",
        "Linux administration",
        "Maintained server infrastructure.",
        "Example Certification",
    )

    for value in expected_content:
        assert value in text


def test_pdf_is_a_valid_document(sample_document: ResumeDocument) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")

    result = render_pdf(sample_document)
    reader = pypdf.PdfReader(BytesIO(result))

    assert result.startswith(b"%PDF")
    assert len(reader.pages) >= 1


def test_pdf_contains_page_number(sample_document: ResumeDocument) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")

    reader = pypdf.PdfReader(BytesIO(render_pdf(sample_document)))
    text = reader.pages[0].extract_text() or ""

    assert "Page 1" in text


def test_all_renderers_handle_unicode_content() -> None:
    document = ResumeDocument(
        title="Élodie García",
        contact=("elodie@example.com",),
        sections=(
            ResumeSection(
                section_id="skills",
                title="Skills",
                blocks=(
                    Paragraph("Résumé development and international support."),
                    BulletList(("Español", "Français", "日本語")),
                ),
            ),
        ),
    )

    markdown = render_markdown(document).decode("utf-8")

    assert "Élodie García" in markdown
    assert "Français" in markdown
    assert "日本語" in markdown

    pytest.importorskip("docx")
    from docx import Document

    word_document = Document(BytesIO(render_docx(document)))
    word_text = "\n".join(paragraph.text for paragraph in word_document.paragraphs)

    assert "Élodie García" in word_text
    assert "日本語" in word_text

    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")

    pdf_reader = pypdf.PdfReader(BytesIO(render_pdf(document)))
    pdf_text = "\n".join(page.extract_text() or "" for page in pdf_reader.pages)

    assert "Élodie García" in pdf_text
    assert "Français" in pdf_text


def test_pdf_escapes_markup_characters() -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")

    document = ResumeDocument(
        title="A&B <Systems>",
        sections=(
            ResumeSection(
                section_id="skills",
                title="Skills & Tools",
                blocks=(Paragraph("Experience with <HTML>, XML & scripting."),),
            ),
        ),
    )

    reader = pypdf.PdfReader(BytesIO(render_pdf(document)))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert "A&B <Systems>" in text
    assert "Skills & Tools" in text
    assert "XML & scripting." in text


def test_empty_optional_fields_render_successfully() -> None:
    document = ResumeDocument(
        title="Alex Morgan",
        sections=(
            ResumeSection(
                section_id="skills",
                title="Skills",
                blocks=(),
            ),
        ),
    )

    markdown = render_markdown(document)
    assert b"# Alex Morgan" in markdown

    pytest.importorskip("docx")
    assert render_docx(document).startswith(b"PK")

    pytest.importorskip("reportlab")
    assert render_pdf(document).startswith(b"%PDF")

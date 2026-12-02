"""Render shared ResumeForge documents into supported output formats.

The shared ResumeDocument model is the source for every output renderer.
Optional document-generation libraries are imported only when needed.
"""

from __future__ import annotations

from html import escape
from io import BytesIO
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docx.document import Document as DocxDocument

from resumeforge.resume_document import (
    BulletList,
    Heading,
    Paragraph,
    ResumeBlock,
    ResumeDocument,
    render_markdown_document,
)

SUPPORTED_FORMATS = ("markdown", "docx", "pdf")


class DocumentRenderError(Exception):
    """Raised when a resume cannot be rendered in the requested format."""


def _xml_text(value: str) -> str:
    """Escape plain text for ReportLab's paragraph markup."""

    return escape(value, quote=False).replace("\n", "<br/>")


def render_markdown(document: ResumeDocument) -> bytes:
    """Render a ResumeDocument as UTF-8 Markdown."""

    return render_markdown_document(document).encode("utf-8")


def _configure_docx_styles(document: DocxDocument) -> None:
    """Configure editable, conventional Word styles."""

    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Inches, Pt, RGBColor

    section = document.sections[0]
    section.top_margin = Inches(0.62)
    section.bottom_margin = Inches(0.62)
    section.left_margin = Inches(0.72)
    section.right_margin = Inches(0.72)

    styles = document.styles

    normal = styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = RGBColor(40, 48, 58)
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.05

    title = styles["Title"]
    title.font.name = "Aptos Display"
    title.font.size = Pt(23)
    title.font.bold = True
    title.font.color.rgb = RGBColor(28, 53, 79)
    title.paragraph_format.space_after = Pt(2)

    for style_name, size in (("Heading 1", 12), ("Heading 2", 10.5), ("Heading 3", 9.5)):
        style = styles[style_name]
        style.font.name = "Aptos"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(28, 53, 79)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(8 if style_name == "Heading 1" else 5)
        style.paragraph_format.space_after = Pt(2)

    custom_styles = {
        "Resume Contact": (8.5, False, RGBColor(75, 85, 95)),
        "Resume Target": (9, True, RGBColor(75, 85, 95)),
        "Resume Label": (9, True, RGBColor(40, 48, 58)),
        "Resume Emphasis": (8.5, False, RGBColor(75, 85, 95)),
    }

    for name, (size, italic, color) in custom_styles.items():
        if name not in styles:
            style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        else:
            style = styles[name]

        style.base_style = normal
        style.font.name = "Aptos"
        style.font.size = Pt(size)
        style.font.italic = italic
        style.font.color.rgb = color
        style.paragraph_format.space_after = Pt(3)

    if "List Bullet" in styles:
        styles["List Bullet"].base_style = normal
        styles["List Bullet"].paragraph_format.left_indent = Inches(0.22)
        styles["List Bullet"].paragraph_format.first_line_indent = Inches(-0.12)
        styles["List Bullet"].paragraph_format.space_after = Pt(1.5)


def _add_docx_block(document: DocxDocument, block: ResumeBlock) -> None:
    """Add one semantic content block to a Word document."""

    if isinstance(block, Paragraph):
        style = {
            "normal": "Normal",
            "emphasis": "Resume Emphasis",
            "label": "Resume Label",
        }[block.style]
        paragraph = document.add_paragraph(style=style)
        paragraph.add_run(block.text)
        return

    if isinstance(block, Heading):
        level = min(max(block.level - 1, 1), 3)
        document.add_paragraph(block.text, style=f"Heading {level}")
        return

    if isinstance(block, BulletList):
        for item in block.items:
            if item.strip():
                paragraph = document.add_paragraph(style="List Bullet")
                paragraph.add_run(item)
        return

    raise DocumentRenderError(f"Unsupported document block: {type(block).__name__}")


def render_docx(document: ResumeDocument) -> bytes:
    """Render a ResumeDocument as an editable Word document."""

    try:
        from docx import Document
    except ImportError as exc:
        raise DocumentRenderError(
            "DOCX output requires the optional document dependencies. "
            "Install them with: pip install 'resumeforge[documents]'"
        ) from exc

    word_document = Document()
    _configure_docx_styles(word_document)

    word_document.add_paragraph(document.title, style="Title")

    if document.contact:
        paragraph = word_document.add_paragraph(style="Resume Contact")
        paragraph.add_run("  |  ".join(document.contact))

    if document.target:
        word_document.add_paragraph(
            f"Tailored for: {document.target}",
            style="Resume Target",
        )

    for section in document.sections:
        word_document.add_paragraph(section.title, style="Heading 1")

        for block in section.blocks:
            _add_docx_block(word_document, block)

    output = BytesIO()
    word_document.save(output)
    return output.getvalue()


def _pdf_styles():
    """Create restrained, readable ReportLab paragraph styles."""

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    base = getSampleStyleSheet()
    navy = colors.HexColor("#1C354F")
    body = colors.HexColor("#28303A")
    muted = colors.HexColor("#4B555F")

    return {
        "title": ParagraphStyle(
            "ResumeTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=21,
            leading=24,
            alignment=TA_LEFT,
            textColor=navy,
            spaceAfter=3,
        ),
        "contact": ParagraphStyle(
            "ResumeContact",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=muted,
            spaceAfter=5,
        ),
        "target": ParagraphStyle(
            "ResumeTarget",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8.5,
            leading=11,
            textColor=muted,
            spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "ResumeSection",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13,
            textColor=navy,
            spaceBefore=9,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "heading": ParagraphStyle(
            "ResumeSubheading",
            parent=base["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=11,
            textColor=navy,
            spaceBefore=5,
            spaceAfter=2,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "ResumeBody",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.7,
            leading=11,
            textColor=body,
            spaceAfter=4,
        ),
        "emphasis": ParagraphStyle(
            "ResumeEmphasis",
            parent=base["BodyText"],
            fontName="Helvetica-Oblique",
            fontSize=8,
            leading=10,
            textColor=muted,
            spaceAfter=3,
        ),
        "label": ParagraphStyle(
            "ResumeLabel",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8.7,
            leading=11,
            textColor=body,
            spaceAfter=3,
        ),
        "bullet": ParagraphStyle(
            "ResumeBullet",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.7,
            leading=11,
            leftIndent=12,
            firstLineIndent=-8,
            textColor=body,
            spaceAfter=2,
        ),
    }


def _pdf_block(block: ResumeBlock, styles: dict):
    """Convert one semantic block into ReportLab flowables."""

    from reportlab.platypus import Paragraph as PdfParagraph

    if isinstance(block, Paragraph):
        style_name = {
            "normal": "body",
            "emphasis": "emphasis",
            "label": "label",
        }[block.style]

        return [
            PdfParagraph(
                _xml_text(block.text),
                styles[style_name],
            )
        ]

    if isinstance(block, Heading):
        return [PdfParagraph(_xml_text(block.text), styles["heading"])]

    if isinstance(block, BulletList):
        return [
            PdfParagraph(f"&bull;&nbsp; {_xml_text(item)}", styles["bullet"])
            for item in block.items
            if item.strip()
        ]

    raise DocumentRenderError(f"Unsupported document block: {type(block).__name__}")


def render_pdf(document: ResumeDocument) -> bytes:
    """Render a ResumeDocument as a paginated PDF."""

    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError as exc:
        raise DocumentRenderError(
            "PDF output requires the optional document dependencies. "
            "Install them with: pip install 'resumeforge[documents]'"
        ) from exc

    styles = _pdf_styles()
    output = BytesIO()

    def draw_page_number(canvas, _document) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColorRGB(0.35, 0.39, 0.43)
        canvas.drawRightString(
            letter[0] - 0.68 * inch,
            0.38 * inch,
            f"Page {canvas.getPageNumber()}",
        )
        canvas.restoreState()

    pdf_document = SimpleDocTemplate(
        output,
        pagesize=letter,
        rightMargin=0.68 * inch,
        leftMargin=0.68 * inch,
        topMargin=0.58 * inch,
        bottomMargin=0.58 * inch,
        title=document.title,
        author="ResumeForge",
    )

    story = [Paragraph(_xml_text(document.title), styles["title"])]

    if document.contact:
        story.append(
            Paragraph(
                _xml_text("  |  ".join(document.contact)),
                styles["contact"],
            )
        )

    if document.target:
        story.append(
            Paragraph(
                _xml_text(f"Tailored for: {document.target}"),
                styles["target"],
            )
        )

    for section in document.sections:
        story.append(Paragraph(_xml_text(section.title), styles["section"]))

        for block in section.blocks:
            story.extend(_pdf_block(block, styles))

        story.append(Spacer(1, 2))

    pdf_document.build(
        story,
        onFirstPage=draw_page_number,
        onLaterPages=draw_page_number,
    )
    return output.getvalue()


def render_document(document: ResumeDocument, output_format: str) -> bytes:
    """Render a ResumeDocument into one supported format."""

    if output_format == "markdown":
        return render_markdown(document)

    if output_format == "docx":
        return render_docx(document)

    if output_format == "pdf":
        return render_pdf(document)

    raise DocumentRenderError(f"Unsupported resume format: {output_format!r}")

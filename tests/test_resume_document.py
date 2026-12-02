import pytest

from resumeforge.resume_document import (
    BulletList,
    Heading,
    Paragraph,
    ResumeDocument,
    ResumeSection,
    render_markdown_document,
)


def test_render_basic_markdown_document():
    document = ResumeDocument(
        title="Alex Example",
        contact=("alex@example.com", "555-0100"),
        target="Systems Administrator",
        sections=(
            ResumeSection(
                section_id="professional_summary",
                title="Professional Summary",
                blocks=(Paragraph("Experienced IT professional."),),
            ),
        ),
    )

    result = render_markdown_document(document)

    assert "# Alex Example" in result
    assert "alex@example.com" in result
    assert "555-0100" in result
    assert "*Tailored for: Systems Administrator*" in result
    assert "## Professional Summary" in result
    assert "Experienced IT professional." in result


def test_render_supports_subheadings_and_paragraph_styles():
    document = ResumeDocument(
        title="Alex Example",
        sections=(
            ResumeSection(
                section_id="experience",
                title="Professional Experience",
                blocks=(
                    Heading("Systems Administrator", level=3),
                    Paragraph("Example Company | 2020–2025", style="emphasis"),
                    Paragraph("Managed enterprise systems."),
                    Heading("Key Responsibilities", level=4),
                    BulletList(("Managed servers", "Supported users")),
                    Paragraph("Technical Skills", style="label"),
                ),
            ),
        ),
    )

    result = render_markdown_document(document)

    assert "### Systems Administrator" in result
    assert r"*Example Company \| 2020–2025*" in result
    assert "Managed enterprise systems." in result
    assert "#### Key Responsibilities" in result
    assert "- Managed servers" in result
    assert "- Supported users" in result
    assert "**Technical Skills**" in result


def test_markdown_renderer_escapes_plain_text_special_characters():
    document = ResumeDocument(
        title="Alex Example",
        sections=(
            ResumeSection(
                section_id="skills",
                title="Skills",
                blocks=(
                    BulletList(
                        (
                            "C#",
                            "PowerShell [advanced]",
                            "Python *and* automation",
                            "Command `line` tools",
                            "Windows Server | Linux",
                            "Example <value>",
                        )
                    ),
                ),
            ),
        ),
    )

    result = render_markdown_document(document)

    assert "C#" in result
    assert r"PowerShell \[advanced\]" in result
    assert r"Python \*and\* automation" in result
    assert r"Command \`line\` tools" in result
    assert r"Windows Server \| Linux" in result
    assert r"Example \<value\>" in result


def test_markdown_renderer_preserves_multiline_paragraphs():
    document = ResumeDocument(
        title="Alex Example",
        sections=(
            ResumeSection(
                section_id="summary",
                title="Summary",
                blocks=(Paragraph("First line.\nSecond line."),),
            ),
        ),
    )

    result = render_markdown_document(document)

    assert "First line.\nSecond line." in result


def test_resume_document_rejects_duplicate_section_ids():
    with pytest.raises(ValueError, match="duplicate"):
        ResumeDocument(
            title="Alex Example",
            sections=(
                ResumeSection("skills", "Skills", ()),
                ResumeSection("skills", "Additional Skills", ()),
            ),
        )


def test_resume_section_rejects_empty_section_id():
    with pytest.raises(ValueError, match="section ID"):
        ResumeSection(
            section_id="",
            title="Skills",
            blocks=(),
        )


def test_heading_rejects_unsupported_levels():
    with pytest.raises(ValueError, match="level"):
        Heading("Invalid Heading", level=2)


def test_paragraph_rejects_unsupported_styles():
    with pytest.raises(ValueError, match="style"):
        Paragraph("Example text", style="invalid")


def test_resume_document_is_immutable():
    document = ResumeDocument(title="Alex Example")

    with pytest.raises(AttributeError):
        document.title = "Changed Name"


def test_bullet_list_requires_tuple():
    with pytest.raises(TypeError, match="tuple"):
        BulletList(items=["First item", "Second item"])

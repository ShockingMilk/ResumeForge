
import pytest
import yaml

from resumeforge.job_postings import (
    JobPostingError,
    analyze_posting,
    extract_requirements,
    import_posting,
    list_postings,
    main,
)

SAMPLE_POSTING = """
Systems Administrator

Required Qualifications:
- Minimum of three years of experience administering Windows Server.
- Must possess experience with network troubleshooting.
- Bachelor's degree in Information Technology or equivalent experience.

Preferred Qualifications:
- Experience with Linux administration is preferred.
- Microsoft certification is a plus.

Responsibilities:
- Maintain server infrastructure and monitor system availability.
- Support users and troubleshoot technical problems.
"""


def test_extract_requirements():
    requirements = extract_requirements(SAMPLE_POSTING)

    assert len(requirements) >= 5

    classifications = {
        item["classification"] for item in requirements
    }

    assert "required" in classifications
    assert "preferred" in classifications
    assert "inferred" in classifications

    for item in requirements:
        assert item["requirement_id"].startswith("REQ-")
        assert item["text"]
        assert item["category"]
        assert item["review_status"] == "needs_review"


def test_requirement_ids_are_stable():
    first = extract_requirements(SAMPLE_POSTING)
    second = extract_requirements(SAMPLE_POSTING)

    assert [
        item["requirement_id"] for item in first
    ] == [
        item["requirement_id"] for item in second
    ]


def test_import_pasted_posting(tmp_path):
    metadata = import_posting(
        tmp_path,
        title="Systems Administrator",
        company="Example Organization",
        location="Remote",
        pasted_text=SAMPLE_POSTING,
    )

    job_id = metadata["job_id"]
    incoming = tmp_path / "job-postings" / "incoming" / job_id

    assert (incoming / "source.txt").is_file()
    assert (incoming / "extracted.txt").read_text(
        encoding="utf-8"
    ) == SAMPLE_POSTING

    stored_metadata = yaml.safe_load(
        (incoming / "posting.yaml").read_text(
            encoding="utf-8"
        )
    )

    assert stored_metadata["title"] == "Systems Administrator"
    assert stored_metadata["company"] == "Example Organization"
    assert stored_metadata["analysis_status"] == "not_analyzed"


def test_import_file_preserves_original(tmp_path):
    source = tmp_path / "posting.md"
    source.write_text(SAMPLE_POSTING, encoding="utf-8")

    metadata = import_posting(
        tmp_path,
        title="Systems Administrator",
        source_file=source,
    )

    stored_source = (
        tmp_path
        / "job-postings"
        / "incoming"
        / metadata["job_id"]
        / "source.md"
    )

    assert stored_source.read_bytes() == source.read_bytes()


def test_analyze_posting_creates_yaml(tmp_path):
    metadata = import_posting(
        tmp_path,
        title="Systems Administrator",
        pasted_text=SAMPLE_POSTING,
    )

    analysis = analyze_posting(
        tmp_path,
        metadata["job_id"],
    )

    analysis_path = (
        tmp_path
        / "job-postings"
        / "analyzed"
        / f"{metadata['job_id']}.yaml"
    )

    assert analysis_path.is_file()
    assert analysis["analysis_status"] == "draft_needs_review"
    assert analysis["analysis_method"] == "deterministic_rules"
    assert analysis["requirement_count"] == len(
        analysis["requirements"]
    )

    stored_analysis = yaml.safe_load(
        analysis_path.read_text(encoding="utf-8")
    )

    assert stored_analysis["job_id"] == metadata["job_id"]


def test_analysis_updates_posting_status(tmp_path):
    metadata = import_posting(
        tmp_path,
        title="Systems Administrator",
        pasted_text=SAMPLE_POSTING,
    )

    analyze_posting(tmp_path, metadata["job_id"])

    metadata_path = (
        tmp_path
        / "job-postings"
        / "incoming"
        / metadata["job_id"]
        / "posting.yaml"
    )

    stored_metadata = yaml.safe_load(
        metadata_path.read_text(encoding="utf-8")
    )

    assert stored_metadata["analysis_status"] == "draft_needs_review"


def test_list_postings(tmp_path):
    import_posting(
        tmp_path,
        title="Systems Administrator",
        pasted_text=SAMPLE_POSTING,
    )

    postings = list_postings(tmp_path)

    assert len(postings) == 1
    assert postings[0]["title"] == "Systems Administrator"


def test_duplicate_posting_is_rejected(tmp_path):
    arguments = {
        "title": "Systems Administrator",
        "pasted_text": SAMPLE_POSTING,
    }

    import_posting(tmp_path, **arguments)

    with pytest.raises(JobPostingError, match="already exists"):
        import_posting(tmp_path, **arguments)


def test_missing_source_is_rejected(tmp_path):
    with pytest.raises(JobPostingError, match="does not exist"):
        import_posting(
            tmp_path,
            title="Missing Posting",
            source_file=tmp_path / "missing.txt",
        )


def test_unsupported_file_type_is_rejected(tmp_path):
    source = tmp_path / "posting.csv"
    source.write_text("Example", encoding="utf-8")

    with pytest.raises(JobPostingError, match="Unsupported file type"):
        import_posting(
            tmp_path,
            title="Unsupported Posting",
            source_file=source,
        )


def test_empty_posting_is_rejected(tmp_path):
    with pytest.raises(JobPostingError, match="no extractable text"):
        import_posting(
            tmp_path,
            title="Empty Posting",
            pasted_text="   ",
        )


def test_cli_import_and_analyze(tmp_path):
    result = main(
        [
            "--root", str(tmp_path),
            "import",
            "--title", "Systems Administrator",
            "--text", SAMPLE_POSTING,
        ]
    )

    assert result == 0

    postings = list_postings(tmp_path)
    assert len(postings) == 1

    result = main(
        [
            "--root", str(tmp_path),
            "analyze",
            postings[0]["job_id"],
        ]
    )

    assert result == 0

    analysis_path = (
        tmp_path
        / "job-postings"
        / "analyzed"
        / f"{postings[0]['job_id']}.yaml"
    )

    assert analysis_path.is_file()


def test_inline_required_heading_is_preserved():
    text = (
        "Required qualifications: "
        "Minimum of three years of Windows Server administration experience."
    )

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "required"
    assert requirements[0]["source_section"] == "Required qualifications"


def test_inline_preferred_heading_is_preserved():
    text = (
        "Preferred qualifications: "
        "Linux administration experience is preferred."
    )

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "preferred"
    assert requirements[0]["source_section"] == "Preferred qualifications"


def test_standalone_heading_is_preserved():
    text = """
    Required Qualifications:
    - Minimum of three years of Windows Server administration experience.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["source_section"] == "Required Qualifications"
    assert requirements[0]["classification"] == "required"


def test_heading_recognition_is_case_insensitive():
    text = """
    REQUIRED QUALIFICATIONS:
    - Three years of Windows Server administration experience.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "required"
    assert requirements[0]["source_section"] == "REQUIRED QUALIFICATIONS"


def test_multiple_inline_sections():
    text = """
    Required qualifications: Three years of Windows Server administration experience.
    Preferred qualifications: Linux administration experience is preferred.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 2

    assert requirements[0]["classification"] == "required"
    assert requirements[0]["source_section"] == "Required qualifications"

    assert requirements[1]["classification"] == "preferred"
    assert requirements[1]["source_section"] == "Preferred qualifications"


def test_requirement_can_have_multiple_categories():
    text = (
        "Minimum of three years of Windows Server "
        "administration experience."
    )

    requirements = extract_requirements(text)
    requirement = requirements[0]

    assert requirement["category"] == "experience"
    assert "experience" in requirement["categories"]
    assert "technical_skill" in requirement["categories"]


def test_windows_server_skill_tags():
    text = (
        "Experience administering Windows Server "
        "in an enterprise environment."
    )

    requirements = extract_requirements(text)

    assert "windows_server" in requirements[0]["skill_tags"]
    assert "system_administration" in requirements[0]["skill_tags"]


def test_linux_skill_tags():
    text = "Linux administration experience is preferred."

    requirements = extract_requirements(text)

    assert "linux" in requirements[0]["skill_tags"]
    assert "system_administration" in requirements[0]["skill_tags"]


def test_networking_and_troubleshooting_skill_tags():
    text = (
        "Knowledge of networking and troubleshooting "
        "is required."
    )

    requirements = extract_requirements(text)

    assert "networking" in requirements[0]["skill_tags"]
    assert "troubleshooting" in requirements[0]["skill_tags"]


def test_unrecognized_heading_is_not_a_requirement():
    text = """
    About the Company:
    We are a growing organization providing IT services.

    Required Qualifications:
    - Three years of Windows Server administration experience.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["source_section"] == "Required Qualifications"


def test_analysis_uses_version_three_schema(tmp_path):
    metadata = import_posting(
        tmp_path,
        title="Systems Administrator",
        pasted_text=(
            "Required qualifications: "
            "Three years of Windows Server administration experience."
        ),
    )

    analysis = analyze_posting(tmp_path, metadata["job_id"])
    requirement = analysis["requirements"][0]

    assert analysis["analysis_version"] == 3
    assert requirement["classification"] == "required"
    assert requirement["classification_conflict"] is False
    

def test_requirement_sentences_are_not_mistaken_for_headings():
    text = """
    Required Qualifications:
    - Three years of Windows Server administration experience.

    Preferred Qualifications:
    - Experience with Linux administration is preferred.
    - Microsoft certification is a plus.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 3

    assert requirements[0]["classification"] == "required"
    assert requirements[0]["source_section"] == "Required Qualifications"

    assert requirements[1]["classification"] == "preferred"
    assert requirements[1]["source_section"] == "Preferred Qualifications"

    assert requirements[2]["classification"] == "preferred"
    assert requirements[2]["source_section"] == "Preferred Qualifications"


def test_required_section_with_preferred_requirement_flags_conflict():
    text = """
    Required qualifications:
    - Three years of Windows Server administration experience.
    - Linux administration experience is preferred.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 2

    assert requirements[0]["classification"] == "required"
    assert requirements[0]["classification_conflict"] is False

    assert requirements[1]["classification"] == "preferred"
    assert requirements[1]["source_section"] == "Required qualifications"
    assert requirements[1]["classification_conflict"] is True


def test_preferred_section_with_required_requirement_flags_conflict():
    text = """
    Preferred qualifications:
    - Five years of systems administration experience is required.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "required"
    assert requirements[0]["classification_conflict"] is True


def test_matching_section_and_requirement_do_not_flag_conflict():
    text = """
    Preferred qualifications:
    - Linux administration experience is preferred.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "preferred"
    assert requirements[0]["classification_conflict"] is False


def test_unclassified_section_does_not_flag_conflict():
    text = """
    Technical skills:
    - Linux administration experience is preferred.
    """

    requirements = extract_requirements(text)

    assert len(requirements) == 1
    assert requirements[0]["classification"] == "preferred"
    assert requirements[0]["classification_conflict"] is False

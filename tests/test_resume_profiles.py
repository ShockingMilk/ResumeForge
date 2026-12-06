from __future__ import annotations

from pathlib import Path

import pytest

from resumeforge.initialization import initialize_workspace
from resumeforge.resume_generation import (
    ResumeGenerationError,
    _apply_profile_section_order,
)
from resumeforge.resume_profiles import (
    DEFAULT_PROFILE_ID,
    SECTION_IDS,
    ResumeProfileError,
    list_resume_profiles,
    load_resume_profile,
    validate_resume_profile,
)


def _copy_profiles(root: Path) -> None:
    """Initialize the workspace with bundled resume profiles."""
    initialize_workspace(root)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE_SOURCE = PROJECT_ROOT / "config" / "resume_profiles"


def _copy_profiles(root: Path) -> None:
    """Initialize the workspace with bundled resume profiles."""
    initialize_workspace(root)


def test_all_four_profiles_load(tmp_path: Path) -> None:
    _copy_profiles(tmp_path)

    profiles = list_resume_profiles(tmp_path)

    assert {item["profile_id"] for item in profiles} == {
        "usajobs",
        "corporate",
        "technical",
        "general",
    }


@pytest.mark.parametrize(
    "profile_id",
    [
        "usajobs",
        "corporate",
        "technical",
        "general",
    ],
)
def test_profile_contains_all_known_sections(
    tmp_path: Path,
    profile_id: str,
) -> None:
    _copy_profiles(tmp_path)

    profile = load_resume_profile(tmp_path, profile_id)

    assert set(profile["section_order"]) == SECTION_IDS
    assert set(profile["enabled_sections"]) == SECTION_IDS


def test_general_is_the_default_profile() -> None:
    assert DEFAULT_PROFILE_ID == "general"


def test_profile_rejects_unknown_sections() -> None:
    profile = {
        "profile_id": "invalid",
        "name": "Invalid",
        "version": "1.0",
        "description": "Invalid test profile.",
        "section_order": [
            *sorted(SECTION_IDS - {"skills"}),
            "unknown_section",
        ],
        "enabled_sections": ["unknown_section"],
    }

    with pytest.raises(
        ResumeProfileError,
        match="unknown sections",
    ):
        validate_resume_profile(profile)


def test_profile_rejects_duplicate_sections() -> None:
    section_order = sorted(SECTION_IDS)

    profile = {
        "profile_id": "invalid",
        "name": "Invalid",
        "version": "1.0",
        "description": "Invalid test profile.",
        "section_order": section_order + [section_order[0]],
        "enabled_sections": section_order,
    }

    with pytest.raises(
        ResumeProfileError,
        match="duplicate sections",
    ):
        validate_resume_profile(profile)


def test_profile_rejects_missing_section_order_entries() -> None:
    section_order = sorted(SECTION_IDS)
    section_order.pop()

    profile = {
        "profile_id": "invalid",
        "name": "Invalid",
        "version": "1.0",
        "description": "Invalid test profile.",
        "section_order": section_order,
        "enabled_sections": section_order,
    }

    with pytest.raises(
        ResumeProfileError,
        match="missing section order entries",
    ):
        validate_resume_profile(profile)


def test_profile_rejects_empty_enabled_sections() -> None:
    profile = {
        "profile_id": "invalid",
        "name": "Invalid",
        "version": "1.0",
        "description": "Invalid test profile.",
        "section_order": sorted(SECTION_IDS),
        "enabled_sections": [],
    }

    with pytest.raises(
        ResumeProfileError,
        match="must enable at least one section",
    ):
        validate_resume_profile(profile)


def test_profile_id_must_match_requested_id(
    tmp_path: Path,
) -> None:
    _copy_profiles(tmp_path)

    profile = load_resume_profile(tmp_path, "corporate")

    with pytest.raises(
        ResumeProfileError,
        match="ID mismatch",
    ):
        validate_resume_profile(profile, "general")


def test_profile_path_rejects_path_traversal(
    tmp_path: Path,
) -> None:
    with pytest.raises(
        ResumeProfileError,
        match="Invalid resume profile ID",
    ):
        load_resume_profile(tmp_path, "../general")


def test_unknown_profile_is_reported(
    tmp_path: Path,
) -> None:
    _copy_profiles(tmp_path)

    with pytest.raises(
        ResumeProfileError,
        match="was not found",
    ):
        load_resume_profile(tmp_path, "academic")


def test_profile_changes_section_order_without_changing_content() -> None:
    markdown = (
        "# Alex Example\n"
        "\n"
        "Contact information\n"
        "\n"
        "## Skills\n"
        "\n"
        "- Windows Server\n"
        "\n"
        "## Professional Experience\n"
        "\n"
        "- Systems Administrator\n"
    )

    profile = {
        "section_order": [
            "professional_experience",
            "skills",
            *sorted(
                SECTION_IDS
                - {
                    "professional_experience",
                    "skills",
                }
            ),
        ],
        "enabled_sections": sorted(SECTION_IDS),
    }

    result = _apply_profile_section_order(markdown, profile)

    assert result.index("## Professional Experience") < result.index("## Skills")
    assert "- Windows Server" in result
    assert "- Systems Administrator" in result
    assert "# Alex Example" in result


def test_profile_refuses_to_silently_omit_approved_content() -> None:
    markdown = "# Alex Example\n\n## Skills\n\n- Windows Server\n"

    profile = {
        "section_order": sorted(SECTION_IDS),
        "enabled_sections": sorted(SECTION_IDS - {"skills"}),
    }

    with pytest.raises(
        ResumeGenerationError,
        match="disables sections containing approved content",
    ):
        _apply_profile_section_order(markdown, profile)

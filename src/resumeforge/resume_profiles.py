"""Load and validate configurable ResumeForge resume profiles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PROFILE_DIRECTORY = Path("config") / "resume_profiles"
DEFAULT_PROFILE_ID = "general"

SECTION_IDS = {
    "professional_summary",
    "skills",
    "professional_experience",
    "selected_achievements",
    "projects",
    "education",
    "certifications",
    "volunteer_experience",
}

SECTION_HEADINGS = {
    "professional_summary": "Professional Summary",
    "skills": "Skills",
    "professional_experience": "Professional Experience",
    "selected_achievements": "Selected Achievements",
    "projects": "Projects",
    "education": "Education",
    "certifications": "Certifications",
    "volunteer_experience": "Volunteer Experience",
}


class ResumeProfileError(Exception):
    """Raised when a resume profile is missing or invalid."""


def _profile_path(root: Path, profile_id: str) -> Path:
    """Resolve a profile path while preventing path traversal."""

    if (
        not isinstance(profile_id, str)
        or not profile_id
        or any(
            character not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for character in profile_id
        )
    ):
        raise ResumeProfileError(f"Invalid resume profile ID: {profile_id!r}")

    return root / PROFILE_DIRECTORY / f"{profile_id}.yaml"


def validate_resume_profile(
    profile: dict[str, Any],
    expected_profile_id: str | None = None,
) -> dict[str, Any]:
    """Validate and return a resume profile mapping."""

    if not isinstance(profile, dict):
        raise ResumeProfileError("Resume profile must be a YAML mapping.")

    profile_id = profile.get("profile_id")
    name = profile.get("name")
    version = profile.get("version")
    description = profile.get("description")
    section_order = profile.get("section_order")
    enabled_sections = profile.get("enabled_sections")

    if not isinstance(profile_id, str) or not profile_id:
        raise ResumeProfileError("Resume profile requires a non-empty profile_id.")

    if expected_profile_id and profile_id != expected_profile_id:
        raise ResumeProfileError(
            f"Resume profile ID mismatch: expected '{expected_profile_id}', found '{profile_id}'."
        )

    if not isinstance(name, str) or not name.strip():
        raise ResumeProfileError(f"Profile '{profile_id}' requires a name.")

    if not isinstance(version, str) or not version.strip():
        raise ResumeProfileError(f"Profile '{profile_id}' requires a version string.")

    if not isinstance(description, str) or not description.strip():
        raise ResumeProfileError(f"Profile '{profile_id}' requires a description.")

    if not isinstance(section_order, list):
        raise ResumeProfileError(f"Profile '{profile_id}' section_order must be a list.")

    if not all(isinstance(item, str) for item in section_order):
        raise ResumeProfileError(f"Profile '{profile_id}' section_order must contain strings.")

    if len(section_order) != len(set(section_order)):
        raise ResumeProfileError(f"Profile '{profile_id}' contains duplicate sections.")

    unknown_order = set(section_order) - SECTION_IDS
    if unknown_order:
        raise ResumeProfileError(
            f"Profile '{profile_id}' has unknown sections: " + ", ".join(sorted(unknown_order))
        )

    missing_order = SECTION_IDS - set(section_order)
    if missing_order:
        raise ResumeProfileError(
            f"Profile '{profile_id}' is missing section order entries: "
            + ", ".join(sorted(missing_order))
        )

    if not isinstance(enabled_sections, list):
        raise ResumeProfileError(f"Profile '{profile_id}' enabled_sections must be a list.")

    if not all(isinstance(item, str) for item in enabled_sections):
        raise ResumeProfileError(f"Profile '{profile_id}' enabled_sections must contain strings.")

    if len(enabled_sections) != len(set(enabled_sections)):
        raise ResumeProfileError(f"Profile '{profile_id}' contains duplicate enabled sections.")

    unknown_enabled = set(enabled_sections) - SECTION_IDS
    if unknown_enabled:
        raise ResumeProfileError(
            f"Profile '{profile_id}' enables unknown sections: "
            + ", ".join(sorted(unknown_enabled))
        )

    if not set(enabled_sections).issubset(section_order):
        raise ResumeProfileError(
            f"Profile '{profile_id}' enables sections absent from section_order."
        )

    if not enabled_sections:
        raise ResumeProfileError(f"Profile '{profile_id}' must enable at least one section.")

    return profile


def load_resume_profile(
    root: str | Path,
    profile_id: str = DEFAULT_PROFILE_ID,
) -> dict[str, Any]:
    """Load and validate one profile from the workspace configuration."""

    project_root = Path(root).expanduser().resolve()
    path = _profile_path(project_root, profile_id)

    if not path.is_file():
        raise ResumeProfileError(f"Resume profile '{profile_id}' was not found: {path}")

    try:
        with path.open("r", encoding="utf-8") as handle:
            profile = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ResumeProfileError(f"Could not read resume profile {path}: {exc}") from exc

    return validate_resume_profile(profile, profile_id)


def list_resume_profiles(root: str | Path) -> list[dict[str, str]]:
    """List valid profile IDs, names, versions, and descriptions."""

    project_root = Path(root).expanduser().resolve()
    directory = project_root / PROFILE_DIRECTORY

    if not directory.is_dir():
        raise ResumeProfileError(f"Resume profile directory not found: {directory}")

    profiles = []

    for path in sorted(directory.glob("*.yaml")):
        profile = load_resume_profile(
            project_root,
            path.stem,
        )
        profiles.append(
            {
                "profile_id": profile["profile_id"],
                "name": profile["name"],
                "version": profile["version"],
                "description": profile["description"],
            }
        )

    return profiles

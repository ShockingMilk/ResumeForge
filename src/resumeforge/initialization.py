"""Initialize a local ResumeForge workspace."""

from importlib.resources import files
from pathlib import Path

import yaml

from resumeforge.paths import ensure_directory

PROFILE_TEMPLATE = {
    "schema_version": "1.0",
    "profile_id": "PROFILE-001",
    "display_name": "",
    "professional_summary": "",
    "contact": {
        "email": "",
        "phone": "",
        "location": "",
        "website": "",
        "linkedin": "",
    },
    "preferences": {
        "target_roles": [],
        "industries": [],
        "preferred_output_profile": "general",
    },
    "metadata": {
        "created": "",
        "updated": "",
        "notes": "",
    },
}

DIRECTORIES = (
    "config",
    "config/resume_profiles",
    "schemas",
    "data/personal",
    "data/career/employment",
    "data/career/achievements",
    "data/career/education",
    "data/career/certifications",
    "data/career/skills",
    "data/career/projects",
    "data/career/volunteer",
    "data/evidence",
    "job-postings/incoming",
    "job-postings/analyzed",
    "applications",
    "output",
)


def _copy_bundled_schemas(root: Path, created: list[Path]) -> None:
    """Copy missing bundled JSON schemas into the workspace."""
    bundled_schemas = files("resumeforge").joinpath("schemas")

    if not bundled_schemas.is_dir():
        raise FileNotFoundError("Bundled ResumeForge schemas are unavailable.")

    destination_directory = root / "schemas"

    for schema in sorted(bundled_schemas.iterdir(), key=lambda item: item.name):
        if not schema.is_file() or not schema.name.endswith(".schema.json"):
            continue

        destination = destination_directory / schema.name

        if destination.exists():
            continue

        destination.write_bytes(schema.read_bytes())
        created.append(destination)


def _copy_bundled_resume_profiles(root: Path, created: list[Path]) -> None:
    """Copy missing bundled resume profiles into the workspace."""
    bundled_profiles = files("resumeforge").joinpath(
        "defaults",
        "resume_profiles",
    )

    if not bundled_profiles.is_dir():
        raise FileNotFoundError("Bundled resume profiles are unavailable.")

    destination_directory = root / "config" / "resume_profiles"

    for profile in sorted(bundled_profiles.iterdir(), key=lambda item: item.name):
        if not profile.is_file() or profile.suffix.lower() != ".yaml":
            continue

        destination = destination_directory / profile.name

        if destination.exists():
            continue

        destination.write_bytes(profile.read_bytes())
        created.append(destination)


def initialize_workspace(root: Path) -> list[Path]:
    """Create the local workspace without overwriting existing files."""
    created: list[Path] = []

    for directory in DIRECTORIES:
        path = root / directory
        existed = path.exists()
        ensure_directory(path)

        if not existed:
            created.append(path)

    _copy_bundled_schemas(root, created)
    _copy_bundled_resume_profiles(root, created)

    profile_path = root / "data/personal/profile.yaml"

    if not profile_path.exists():
        profile_path.write_text(
            yaml.safe_dump(
                PROFILE_TEMPLATE,
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        created.append(profile_path)

    return created

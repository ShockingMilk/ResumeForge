"""Initialize a local ResumeForge workspace."""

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


def initialize_workspace(root: Path) -> list[Path]:
    """Create the local workspace without overwriting existing files."""
    created: list[Path] = []

    for directory in DIRECTORIES:
        path = root / directory
        existed = path.exists()
        ensure_directory(path)

        if not existed:
            created.append(path)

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

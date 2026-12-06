from pathlib import Path

from resumeforge.initialization import initialize_workspace

EXPECTED_SCHEMAS = {
    "achievement.schema.json",
    "application.schema.json",
    "certification.schema.json",
    "education.schema.json",
    "employment.schema.json",
    "evidence.schema.json",
    "profile.schema.json",
    "project.schema.json",
    "skill.schema.json",
    "volunteer.schema.json",
}

EXPECTED_RESUME_PROFILES = {
    "corporate.yaml",
    "general.yaml",
    "technical.yaml",
    "usajobs.yaml",
}


def test_initialize_creates_workspace(tmp_path: Path) -> None:
    created = initialize_workspace(tmp_path)

    assert created
    assert (tmp_path / "data/personal/profile.yaml").exists()

    expected_directories = [
        "data/career/employment",
        "data/career/achievements",
        "data/career/education",
        "data/career/certifications",
        "data/career/skills",
        "data/career/projects",
        "data/career/volunteer",
        "data/evidence",
        "applications",
        "config/resume_profiles",
    ]

    for directory in expected_directories:
        assert (tmp_path / directory).is_dir()


def test_initialize_copies_all_bundled_schemas(tmp_path: Path) -> None:
    initialize_workspace(tmp_path)

    schema_directory = tmp_path / "schemas"
    actual_schemas = {path.name for path in schema_directory.glob("*.schema.json")}

    assert actual_schemas == EXPECTED_SCHEMAS


def test_initialize_copies_all_bundled_resume_profiles(tmp_path: Path) -> None:
    initialize_workspace(tmp_path)

    profile_directory = tmp_path / "config" / "resume_profiles"
    actual_profiles = {path.name for path in profile_directory.glob("*.yaml")}

    assert actual_profiles == EXPECTED_RESUME_PROFILES


def test_initialize_does_not_overwrite_profile(tmp_path: Path) -> None:
    profile = tmp_path / "data/personal/profile.yaml"
    profile.parent.mkdir(parents=True)
    profile.write_text("existing: true\n", encoding="utf-8")

    initialize_workspace(tmp_path)

    assert profile.read_text(encoding="utf-8") == "existing: true\n"


def test_initialize_does_not_overwrite_existing_schema(tmp_path: Path) -> None:
    schema = tmp_path / "schemas" / "skill.schema.json"
    schema.parent.mkdir(parents=True)
    schema.write_text('{"custom": true}\n', encoding="utf-8")

    initialize_workspace(tmp_path)

    assert schema.read_text(encoding="utf-8") == '{"custom": true}\n'

    actual_schemas = {path.name for path in (tmp_path / "schemas").glob("*.schema.json")}
    assert actual_schemas == EXPECTED_SCHEMAS


def test_initialize_does_not_overwrite_existing_resume_profile(tmp_path: Path) -> None:
    profile = tmp_path / "config" / "resume_profiles" / "general.yaml"
    profile.parent.mkdir(parents=True)
    profile.write_text("custom: true\n", encoding="utf-8")

    initialize_workspace(tmp_path)

    assert profile.read_text(encoding="utf-8") == "custom: true\n"

    actual_profiles = {
        path.name for path in (tmp_path / "config" / "resume_profiles").glob("*.yaml")
    }
    assert actual_profiles == EXPECTED_RESUME_PROFILES


def test_initialize_is_idempotent(tmp_path: Path) -> None:
    initialize_workspace(tmp_path)
    created_again = initialize_workspace(tmp_path)

    assert created_again == []

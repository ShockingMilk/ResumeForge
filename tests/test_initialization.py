from pathlib import Path

from resumeforge.initialization import initialize_workspace


def test_initialize_creates_workspace(tmp_path: Path) -> None:
    created = initialize_workspace(tmp_path)

    assert created
    assert (tmp_path / "data/personal/profile.yaml").exists()
    assert (tmp_path / "data/career/employment").is_dir()
    assert (tmp_path / "data/career/achievements").is_dir()
    assert (tmp_path / "data/evidence").is_dir()
    assert (tmp_path / "applications").is_dir()


def test_initialize_does_not_overwrite_profile(tmp_path: Path) -> None:
    profile = tmp_path / "data/personal/profile.yaml"
    profile.parent.mkdir(parents=True)
    profile.write_text("existing: true\n", encoding="utf-8")

    initialize_workspace(tmp_path)

    assert profile.read_text(encoding="utf-8") == "existing: true\n"


def test_initialize_is_idempotent(tmp_path: Path) -> None:
    initialize_workspace(tmp_path)
    created_again = initialize_workspace(tmp_path)

    assert created_again == []

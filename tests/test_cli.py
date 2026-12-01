from pathlib import Path

from resumeforge.cli import run_init, run_validate


def test_cli_init_returns_success(tmp_path: Path) -> None:
    result = run_init(tmp_path)

    assert result == 0
    assert (tmp_path / "data/personal/profile.yaml").exists()


def test_cli_validate_returns_success_after_init(tmp_path: Path) -> None:
    # Copy the schemas into the temporary workspace.
    project_root = Path(__file__).resolve().parents[1]
    schemas_source = project_root / "schemas"
    schemas_target = tmp_path / "schemas"

    import shutil

    shutil.copytree(schemas_source, schemas_target)

    run_init(tmp_path)

    assert run_validate(tmp_path) == 0

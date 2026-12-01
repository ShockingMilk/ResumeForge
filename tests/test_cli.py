import shutil
from pathlib import Path

from resumeforge.cli import run_init, run_list, run_show, run_validate


def prepare_workspace(tmp_path: Path) -> Path:
    project_root = Path(__file__).resolve().parents[1]

    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    run_init(tmp_path)

    return tmp_path


def test_cli_init_returns_success(tmp_path: Path) -> None:
    result = run_init(tmp_path)

    assert result == 0
    assert (tmp_path / "data/personal/profile.yaml").exists()


def test_cli_validate_returns_success_after_init(tmp_path: Path) -> None:
    prepare_workspace(tmp_path)

    assert run_validate(tmp_path) == 0


def test_cli_list_empty_workspace(tmp_path: Path) -> None:
    prepare_workspace(tmp_path)

    assert run_list(tmp_path) == 0


def test_cli_show_missing_record(tmp_path: Path) -> None:
    prepare_workspace(tmp_path)

    assert run_show(tmp_path, "EMP-999") == 1

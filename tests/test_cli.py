import shutil
from pathlib import Path

import pytest

from resumeforge import cli
from resumeforge.cli import run_init, run_list, run_show, run_validate

WORKFLOW_MODULES = {
    "jobs": "resumeforge.job_postings",
    "matching": "resumeforge.matching",
    "priorities": "resumeforge.requirement_prioritization",
    "resume": "resumeforge.resume_generation",
    "review": "resumeforge.resume_review",
    "tailor": "resumeforge.resume_tailoring",
    "applications": "resumeforge.application_history",
}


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


@pytest.mark.parametrize(
    ("command", "module_name"),
    WORKFLOW_MODULES.items(),
)
def test_cli_dispatches_workflow_arguments(
    command: str,
    module_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_main(
        arguments: list[str],
        **kwargs: str,
    ) -> int:
        captured["arguments"] = arguments
        captured["kwargs"] = kwargs
        return 7

    class FakeModule:
        main = staticmethod(fake_main)

    def fake_import_module(name: str) -> FakeModule:
        captured["module_name"] = name
        return FakeModule()

    monkeypatch.setattr(cli, "import_module", fake_import_module)

    arguments = [
        "--root",
        "/tmp/resumeforge-test",
        "list",
    ]

    result = cli.main([command, *arguments])

    assert captured["module_name"] == module_name
    assert captured["arguments"] == arguments
    assert result == 7

    if command in {"resume", "review"}:
        assert captured["kwargs"] == {"prog": f"resumeforge {command}"}
    else:
        assert captured["kwargs"] == {}


@pytest.mark.parametrize(
    "command",
    WORKFLOW_MODULES,
)
def test_cli_forwards_workflow_help(
    command: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_main(
        arguments: list[str],
        **kwargs: str,
    ) -> int:
        captured["arguments"] = arguments
        captured["kwargs"] = kwargs
        return 0

    class FakeModule:
        main = staticmethod(fake_main)

    monkeypatch.setattr(
        cli,
        "import_module",
        lambda _: FakeModule(),
    )

    assert cli.main([command, "--help"]) == 0
    assert captured["arguments"] == ["--help"]

    if command in {"resume", "review"}:
        assert captured["kwargs"] == {"prog": f"resumeforge {command}"}
    else:
        assert captured["kwargs"] == {}


def test_cli_doctor_returns_success_after_init(tmp_path: Path) -> None:
    prepare_workspace(tmp_path)

    assert cli.main(["doctor", "--root", str(tmp_path)]) == 0


def test_cli_doctor_returns_failure_for_missing_workspace(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "missing"

    assert cli.main(["doctor", "--root", str(workspace)]) == 1
import shutil
from pathlib import Path

from resumeforge.diagnostics import run_diagnostics
from resumeforge.initialization import initialize_workspace


def prepare_workspace(tmp_path: Path) -> Path:
    project_root = Path(__file__).resolve().parents[1]

    shutil.copytree(project_root / "schemas", tmp_path / "schemas")
    initialize_workspace(tmp_path)

    return tmp_path


def test_diagnostics_pass_for_initialized_workspace(tmp_path: Path) -> None:
    workspace = prepare_workspace(tmp_path)

    results = run_diagnostics(workspace)

    assert results
    assert all(result.status == "PASS" for result in results)


def test_diagnostics_report_missing_schema(tmp_path: Path) -> None:
    workspace = prepare_workspace(tmp_path)
    (workspace / "schemas" / "skill.schema.json").unlink()

    results = run_diagnostics(workspace)

    schema_result = next(
        result for result in results if result.name == "JSON Schemas"
    )

    assert schema_result.status == "FAIL"
    assert "skill.schema.json is missing" in schema_result.message


def test_diagnostics_report_invalid_schema(tmp_path: Path) -> None:
    workspace = prepare_workspace(tmp_path)
    schema_path = workspace / "schemas" / "skill.schema.json"
    schema_path.write_text('{"type": "not-a-valid-schema-type"}', encoding="utf-8")

    results = run_diagnostics(workspace)

    schema_result = next(
        result for result in results if result.name == "JSON Schemas"
    )

    assert schema_result.status == "FAIL"
    assert "skill.schema.json is invalid" in schema_result.message


def test_diagnostics_report_missing_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "missing"

    results = run_diagnostics(workspace)

    root_result = next(
        result for result in results if result.name == "Workspace root"
    )

    assert root_result.status == "FAIL"
    assert "does not exist" in root_result.message
    assert len(results) == 3


def test_diagnostics_do_not_read_or_display_profile_contents(
    tmp_path: Path,
) -> None:
    workspace = prepare_workspace(tmp_path)
    private_marker = "PRIVATE-CAREER-DATA-DO-NOT-DISPLAY"

    profile_path = workspace / "data" / "personal" / "profile.yaml"
    profile_path.write_text(private_marker, encoding="utf-8")

    results = run_diagnostics(workspace)

    assert all(private_marker not in result.message for result in results)


def test_diagnostics_do_not_modify_workspace_files(tmp_path: Path) -> None:
    workspace = prepare_workspace(tmp_path)

    before = {
        path.relative_to(workspace): path.read_bytes()
        for path in workspace.rglob("*")
        if path.is_file()
    }

    run_diagnostics(workspace)

    after = {
        path.relative_to(workspace): path.read_bytes()
        for path in workspace.rglob("*")
        if path.is_file()
    }

    assert after == before

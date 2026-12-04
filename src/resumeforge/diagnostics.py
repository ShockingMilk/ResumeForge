"""Read-only diagnostics for a local ResumeForge workspace."""

import json
import os
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import jsonschema

from resumeforge.initialization import DIRECTORIES
from resumeforge.paths import resolve_project_root
from resumeforge.validation import SCHEMA_FILES


@dataclass(frozen=True)
class DiagnosticResult:
    """One diagnostic check and its outcome."""

    name: str
    status: str
    message: str


def _check_python() -> DiagnosticResult:
    """Report the active Python interpreter version."""
    import sys

    return DiagnosticResult(
        "Python runtime",
        "PASS",
        f"Running Python {sys.version.split()[0]}.",
    )


def _check_dependencies() -> DiagnosticResult:
    """Check whether required runtime packages are installed."""
    required_packages = ("PyYAML", "jsonschema")
    missing: list[str] = []
    installed: list[str] = []

    for package in required_packages:
        try:
            installed_version = version(package)
        except PackageNotFoundError:
            missing.append(package)
        else:
            installed.append(f"{package} {installed_version}")

    if missing:
        return DiagnosticResult(
            "Dependencies",
            "FAIL",
            f"Missing required package(s): {', '.join(missing)}.",
        )

    return DiagnosticResult(
        "Dependencies",
        "PASS",
        f"Required packages available: {', '.join(installed)}.",
    )


def _check_workspace_root(root: Path) -> DiagnosticResult:
    """Check whether the selected workspace root exists."""
    if not root.exists():
        return DiagnosticResult(
            "Workspace root",
            "FAIL",
            "The selected workspace directory does not exist.",
        )

    if not root.is_dir():
        return DiagnosticResult(
            "Workspace root",
            "FAIL",
            "The selected workspace path is not a directory.",
        )

    return DiagnosticResult(
        "Workspace root",
        "PASS",
        "The selected workspace directory exists.",
    )


def _check_directories(root: Path) -> DiagnosticResult:
    """Check for the expected workspace directory structure."""
    missing: list[str] = []
    invalid: list[str] = []

    for directory in DIRECTORIES:
        path = root / directory

        if not path.exists():
            missing.append(directory)
        elif not path.is_dir():
            invalid.append(directory)

    problems: list[str] = []

    if missing:
        problems.append(f"missing: {', '.join(missing)}")

    if invalid:
        problems.append(f"not directories: {', '.join(invalid)}")

    if problems:
        return DiagnosticResult(
            "Workspace structure",
            "FAIL",
            "; ".join(problems),
        )

    return DiagnosticResult(
        "Workspace structure",
        "PASS",
        "All expected workspace directories are present.",
    )


def _check_profile(root: Path) -> DiagnosticResult:
    """Check that the initial profile file exists without reading it."""
    profile_path = root / "data" / "personal" / "profile.yaml"

    if not profile_path.is_file():
        return DiagnosticResult(
            "Personal profile",
            "FAIL",
            "The profile file is missing. Run 'resumeforge init'.",
        )

    return DiagnosticResult(
        "Personal profile",
        "PASS",
        "The profile file exists.",
    )


def _check_schemas(root: Path) -> DiagnosticResult:
    """Check that required JSON Schema files exist and are valid."""
    schemas_dir = root / "schemas"
    problems: list[str] = []

    for _record_type, filename in sorted(SCHEMA_FILES.items()):
        schema_path = schemas_dir / filename

        if not schema_path.is_file():
            problems.append(f"{filename} is missing")
            continue

        try:
            with schema_path.open("r", encoding="utf-8") as file:
                schema = json.load(file)

            jsonschema.Draft202012Validator.check_schema(schema)

        except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as error:
            problems.append(f"{filename} is invalid ({error})")

    if problems:
        return DiagnosticResult(
            "JSON Schemas",
            "FAIL",
            "; ".join(problems),
        )

    return DiagnosticResult(
        "JSON Schemas",
        "PASS",
        f"All {len(SCHEMA_FILES)} required schemas are present and valid.",
    )


def _check_permissions(root: Path) -> DiagnosticResult:
    """Advisory check for access to directories used by workspace operations."""
    writable_directories = (
        directory
        for directory in DIRECTORIES
        if directory.startswith(("data/", "job-postings/", "applications", "output"))
    )

    unavailable: list[str] = []

    for directory in writable_directories:
        path = root / directory

        if path.is_dir() and not os.access(path, os.W_OK | os.X_OK):
            unavailable.append(directory)

    if unavailable:
        return DiagnosticResult(
            "Filesystem permissions",
            "WARN",
            (
                "The current process may not be able to write to: "
                f"{', '.join(unavailable)}. This is an advisory check."
            ),
        )

    return DiagnosticResult(
        "Filesystem permissions",
        "PASS",
        (
            "Expected writable directories appear accessible. "
            "This check cannot guarantee future write operations."
        ),
    )


def run_diagnostics(root: str | Path | None = None) -> list[DiagnosticResult]:
    """Run read-only application and workspace checks."""
    workspace = resolve_project_root(root)

    results = [
        _check_python(),
        _check_dependencies(),
        _check_workspace_root(workspace),
    ]

    if not workspace.is_dir():
        return results

    results.extend(
        [
            _check_directories(workspace),
            _check_profile(workspace),
            _check_schemas(workspace),
            _check_permissions(workspace),
        ]
    )

    return results

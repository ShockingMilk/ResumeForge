"""ResumeForge command-line interface."""

import argparse
import sys
from importlib import import_module
from pathlib import Path
from typing import Any

import yaml

from resumeforge import __version__
from resumeforge.diagnostics import run_diagnostics
from resumeforge.initialization import initialize_workspace
from resumeforge.paths import resolve_project_root
from resumeforge.record_store import find_record, load_records
from resumeforge.records import RECORD_TYPES, create_record_interactively
from resumeforge.validation import validate_workspace

WORKFLOW_MODULES = {
    "jobs": "resumeforge.job_postings",
    "matching": "resumeforge.matching",
    "priorities": "resumeforge.requirement_prioritization",
    "resume": "resumeforge.resume_generation",
    "review": "resumeforge.resume_review",
    "tailor": "resumeforge.resume_tailoring",
    "applications": "resumeforge.application_history",
}


def _valid_port(value: str) -> int:
    """Parse and validate a TCP port number."""
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Port must be an integer.") from error

    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535.")

    return port


def build_parser() -> argparse.ArgumentParser:
    """Build the unified command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="resumeforge",
        description="Privacy-first career portfolio and resume management.",
        epilog=(
            "Workflow commands delegate to their respective modules. "
            "Use 'resumeforge COMMAND --help' for command-specific help."
        ),
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"ResumeForge {__version__}",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        metavar="COMMAND",
    )

    init_parser = subparsers.add_parser(
        "init",
        help="Initialize a local ResumeForge workspace.",
    )
    init_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate career records and references.",
    )
    validate_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Check the local ResumeForge environment and workspace.",
    )
    doctor_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    add_parser = subparsers.add_parser(
        "add",
        help="Interactively add a career record.",
    )
    add_parser.add_argument(
        "record_type",
        choices=sorted(RECORD_TYPES),
        help="Type of record to add.",
    )
    add_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    list_parser = subparsers.add_parser(
        "list",
        help="List career records.",
    )
    list_parser.add_argument(
        "record_type",
        nargs="?",
        choices=sorted(RECORD_TYPES),
        help="Optionally filter by record type.",
    )
    list_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    show_parser = subparsers.add_parser(
        "show",
        help="Display a career record.",
    )
    show_parser.add_argument(
        "record_id",
        help="Record ID, such as EMP-001.",
    )
    show_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )

    web_parser = subparsers.add_parser(
        "web",
        help="Start the local ResumeForge web interface.",
    )
    web_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory.",
    )
    web_parser.add_argument(
        "--port",
        type=_valid_port,
        default=8765,
        help="Local web server port (default: 8765).",
    )

    workflow_help = {
        "jobs": "Import, analyze, and manage job postings.",
        "matching": "Compare reviewed job requirements with career records.",
        "priorities": "Review and prioritize job requirements.",
        "resume": "Manage resume profiles, selections, and generation.",
        "review": "Review generated resumes and record human decisions.",
        "tailor": "Review and generate job-tailored resumes.",
        "applications": "Track applications and preserve historical snapshots.",
    }

    for command, help_text in workflow_help.items():
        workflow_parser = subparsers.add_parser(
            command,
            help=help_text,
            add_help=False,
        )
        workflow_parser.add_argument(
            "arguments",
            nargs=argparse.REMAINDER,
            help=argparse.SUPPRESS,
        )

    return parser


def run_init(root: Path) -> int:
    """Initialize a workspace."""
    root = resolve_project_root(root)
    created = initialize_workspace(root)

    print(f"ResumeForge workspace: {root}")

    if created:
        print("Created:")
        for path in created:
            print(f"  + {path.relative_to(root)}")
    else:
        print("Workspace already initialized. No files were changed.")

    print("\nNext step: resumeforge validate")
    return 0


def run_doctor(root: Path) -> int:
    """Run read-only application and workspace diagnostics."""
    root = resolve_project_root(root)
    results = run_diagnostics(root)

    print(f"ResumeForge diagnostics: {root}\n")

    for result in results:
        print(f"[{result.status}] {result.name}: {result.message}")

    failures = sum(result.status == "FAIL" for result in results)
    warnings = sum(result.status == "WARN" for result in results)

    print(
        f"\nResults: {len(results) - failures - warnings} passed, "
        f"{warnings} warning(s), {failures} failure(s)."
    )

    return 1 if failures else 0


def run_validate(root: Path) -> int:
    """Validate a workspace."""
    root = resolve_project_root(root)
    issues = validate_workspace(root)

    print(f"Validating ResumeForge workspace: {root}")

    if issues:
        print(f"\nFound {len(issues)} validation issue(s):")

        for issue in issues:
            try:
                display_path = issue.file.relative_to(root)
            except ValueError:
                display_path = issue.file

            print(f"  ERROR: {display_path}: {issue.message}")

        return 1

    print("\nValidation successful.")
    return 0


def run_add(root: Path, record_type: str) -> int:
    """Run interactive record creation."""
    root = resolve_project_root(root)

    if not (root / "schemas").is_dir():
        print("Schemas directory not found. Run 'resumeforge init' first.")
        return 1

    try:
        create_record_interactively(root, record_type)
    except KeyboardInterrupt:
        print("\nRecord entry cancelled.")
        return 130
    except (OSError, ValueError, FileExistsError) as error:
        print(f"\nUnable to save record: {error}")
        return 1

    return 0


def _record_title(record: dict[str, Any]) -> str:
    """Choose a useful display label for a record."""
    for field in (
        "title",
        "name",
        "job_title",
        "credential",
        "employer",
        "institution",
        "organization",
    ):
        value = record.get(field)

        if isinstance(value, str) and value.strip():
            return value

    return "(untitled)"


def run_list(root: Path, record_type: str | None = None) -> int:
    """List stored career records."""
    root = resolve_project_root(root)

    try:
        records = load_records(root, record_type)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"Unable to load records: {error}")
        return 1

    if not records:
        print("No career records found.")
        return 0

    print(f"{'ID':<14} {'TYPE':<16} TITLE")
    print("-" * 72)

    for current_type, _, record in sorted(
        records,
        key=lambda item: item[2].get("record_id", ""),
    ):
        record_id = record.get("record_id", "(missing ID)")
        print(f"{record_id:<14} {current_type:<16} {_record_title(record)}")

    print(f"\nTotal records: {len(records)}")
    return 0


def run_show(root: Path, record_id: str) -> int:
    """Display one career record."""
    root = resolve_project_root(root)

    try:
        result = find_record(root, record_id)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"Unable to load records: {error}")
        return 1

    if result is None:
        print(f"Record not found: {record_id}")
        return 1

    record_type, path, record = result

    print(f"Record: {record_id}")
    print(f"Type: {record_type}")
    print(f"File: {path.relative_to(root)}")
    print()

    print(
        yaml.safe_dump(
            record,
            sort_keys=False,
            allow_unicode=True,
        ),
        end="",
    )

    return 0


def run_web(root: Path, port: int) -> int:
    """Start the optional local web interface."""
    root = resolve_project_root(root)

    try:
        from resumeforge.web.app import run_server

        run_server(root, port=port)
    except ImportError as error:
        print(
            "The ResumeForge web interface requires optional dependencies.\n"
            'Install them with: pip install -e ".[web]"\n'
            f"Dependency detail: {error}"
        )
        return 1

    return 0


def _run_workflow(command: str, arguments: list[str]) -> int:
    """Delegate a workflow command to its existing module."""
    module_name = WORKFLOW_MODULES[command]
    module = import_module(module_name)

    if command in {"resume", "review"}:
        return module.main(
            arguments,
            prog=f"resumeforge {command}",
        )

    return module.main(arguments)


def main(argv: list[str] | None = None) -> int:
    """Run the unified command-line application."""
    arguments = list(sys.argv[1:] if argv is None else argv)

    # Delegate workflow commands before the top-level parser
    # attempts to interpret their arguments.
    if arguments and arguments[0] in WORKFLOW_MODULES:
        return _run_workflow(
            arguments[0],
            arguments[1:],
        )

    parser = build_parser()
    args = parser.parse_args(arguments)

    if args.command == "init":
        return run_init(args.root)

    if args.command == "validate":
        return run_validate(args.root)

    if args.command == "add":
        return run_add(args.root, args.record_type)

    if args.command == "list":
        return run_list(args.root, args.record_type)

    if args.command == "show":
        return run_show(args.root, args.record_id)

    if args.command == "doctor":
        return run_doctor(args.root)

    if args.command == "web":
        return run_web(args.root, args.port)

    parser.error("Unknown command.")
    return 2

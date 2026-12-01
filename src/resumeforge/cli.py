"""ResumeForge command-line interface."""

import argparse
from pathlib import Path
from typing import Any

import yaml

from resumeforge import __version__
from resumeforge.initialization import initialize_workspace
from resumeforge.paths import resolve_project_root
from resumeforge.record_store import find_record, load_records
from resumeforge.records import RECORD_TYPES, create_record_interactively
from resumeforge.validation import validate_workspace


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="resumeforge",
        description="Privacy-first career portfolio and resume management.",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"ResumeForge {__version__}",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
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


def main() -> int:
    """Run the command-line application."""
    parser = build_parser()
    args = parser.parse_args()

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

    parser.error("Unknown command.")
    return 2

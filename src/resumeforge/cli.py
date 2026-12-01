"""ResumeForge command-line interface."""

import argparse
from pathlib import Path

from resumeforge import __version__
from resumeforge.initialization import initialize_workspace
from resumeforge.paths import resolve_project_root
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
        help="Workspace directory. Defaults to the current directory.",
    )

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate career records against their schemas.",
    )
    validate_parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory. Defaults to the current directory.",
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


def main() -> int:
    """Run the command-line application."""
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "init":
        return run_init(args.root)

    if args.command == "validate":
        return run_validate(args.root)

    parser.error("Unknown command.")
    return 2

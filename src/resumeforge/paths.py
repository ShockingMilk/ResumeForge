"""Project path utilities."""

from pathlib import Path


def resolve_project_root(root: str | Path | None = None) -> Path:
    """
    Resolve the project root directory.

    If no root is supplied, the current working directory is used.
    """
    if root is None:
        return Path.cwd().resolve()

    return Path(root).expanduser().resolve()


def ensure_directory(path: Path) -> None:
    """Create a directory and its parents if they do not exist."""
    path.mkdir(parents=True, exist_ok=True)

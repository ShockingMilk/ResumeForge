"""Allow ResumeForge to run with python -m resumeforge."""

from resumeforge.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

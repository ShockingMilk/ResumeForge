# Development Guide

## Development environment

Python 3.11 or later is required.

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

## Running tests

Run the complete test suite:

```bash
python -m pytest
```

With coverage:

```bash
python -m pytest --cov=resumeforge --cov-report=term-missing
```

## Linting and formatting

Run Ruff:

```bash
ruff check .
ruff format --check .
```

To apply formatting:

```bash
ruff format .
```

## Project structure

Application code belongs in `src/resumeforge/`.

Automated tests belong in `tests/`.

JSON schemas belong in `src/resumeforge/schemas/`. They are packaged with ResumeForge and copied into each initialized workspace.

Default resume profiles belong in `src/resumeforge/defaults/resume_profiles/`. They are packaged with ResumeForge and copied into each initialized workspace.

User documentation belongs in `docs/`.

Personal workspace data, application history, generation bundles, and generated documents must not be committed to the public template repository.

## Packaging checks

When changing packaged defaults, verify both the built distribution and an isolated installation.

Build a wheel:

```bash
rm -rf /tmp/resumeforge-wheel-check
mkdir -p /tmp/resumeforge-wheel-check

python -m pip wheel . --no-deps \
  --wheel-dir /tmp/resumeforge-wheel-check
```

Install it into a separate target directory:

```bash
rm -rf /tmp/resumeforge-installed-check
mkdir -p /tmp/resumeforge-installed-check

python -m pip install --no-deps \
  --target /tmp/resumeforge-installed-check \
  /tmp/resumeforge-wheel-check/*.whl
```

Run the installed package with the isolated installation on `PYTHONPATH`:

```bash
PYTHONPATH=/tmp/resumeforge-installed-check \
  python -m resumeforge init \
  --root /tmp/resumeforge-installed-check/workspace

PYTHONPATH=/tmp/resumeforge-installed-check \
  python -m resumeforge validate \
  --root /tmp/resumeforge-installed-check/workspace
```

This ensures the test is exercising the installed wheel rather than the source checkout.

## Phase 6 preservation expectations

Changes to application history or resume generation should preserve these behaviors:

- Generation creates a unique input bundle.
- Bundle inputs are copies of the files used at generation time.
- Later changes to source career records do not alter an existing bundle.
- Application snapshots archive the generation bundle and generated artifacts.
- Snapshot manifests record file sizes and SHA-256 fingerprints.
- Verification detects modified, missing, or unexpected archived files.
- Event history remains append-only through normal application operations.
- Legacy snapshots without generation bundles remain verifiable.
- Inspection is read-only and does not replace integrity verification.

Tests should cover changes both before and after snapshot capture. In particular, a test should modify a career source record after resume generation but before snapshot capture and confirm that the archived generation bundle still contains the original generation-time copy.

## Development principles

- Prefer small, focused modules.
- Keep business logic separate from CLI presentation.
- Validate input at system boundaries.
- Avoid unnecessary external services.
- Preserve stable record identifiers.
- Never silently overwrite user data.
- Use deterministic behavior wherever possible.
- Include tests for new functionality.
- Keep personal information out of fixtures and logs.
- Preserve compatibility with existing workspaces where practical.
- Do not weaken integrity checks merely to make a test pass.

## Git workflow

Use `dev` for ongoing development.

Use `main` for stable milestones.

Run tests and lint checks before merging.

Do not commit personal career records, evidence, applications, generation bundles, or generated resumes.

# Development Guide

## Development environment

Python 3.11 or later is required.

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

## Running tests

```bash
python -m pytest
```

With coverage:

```bash
python -m pytest --cov=resumeforge --cov-report=term-missing
```

## Linting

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

User documentation belongs in `docs/`.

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

## Git workflow

Use `dev` for ongoing development.

Use `main` for stable milestones.

Run tests and lint checks before merging.

Do not commit personal career records, evidence, applications, or generated resumes.

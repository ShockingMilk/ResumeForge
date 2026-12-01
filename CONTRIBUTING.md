# Contributing to ResumeForge

Thank you for your interest in ResumeForge.

## Contribution expectations

Contributions should support the project's core principles:

- Privacy first.
- Accuracy over embellishment.
- Evidence-backed claims.
- User control.
- Offline capability.
- Maintainable modular architecture.

## Before submitting changes

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

Run:

```bash
python -m pytest
ruff check .
ruff format --check .
```

## Code expectations

- Use type hints where practical.
- Write focused functions and modules.
- Avoid unnecessary dependencies.
- Include automated tests for new behavior.
- Document new configuration options.
- Preserve backward compatibility where practical.
- Never add real personal career information to examples or tests.

## Privacy requirements

Do not submit:

- Real resumes.
- Personal contact information.
- Employer-confidential material.
- Private evidence documents.
- Credentials or access tokens.

Use synthetic test data.

## Pull requests

Pull requests should explain:

1. The problem being addressed.
2. The proposed change.
3. Any architectural implications.
4. Tests performed.
5. Any privacy or security considerations.

## Licensing

By contributing, you agree that your contributions may be distributed under the project's applicable software and documentation licenses.

# ResumeForge

**A privacy-first, version-controlled career portfolio and tailored resume generation system.**

ResumeForge helps individuals maintain a structured record of their professional history and use that information to produce accurate, targeted resumes for different job opportunities.

Rather than maintaining multiple disconnected resumes, ResumeForge separates the master career record from individual applications.

## Project goals

- Maintain a structured master career portfolio.
- Preserve employment history, accomplishments, skills, education, certifications, and projects.
- Import and analyze job postings.
- Match job requirements against documented experience.
- Identify missing information without assuming the user lacks a qualification.
- Generate tailored resumes for different application environments.
- Preserve the source records and selections used for each application.
- Operate locally without requiring AI or cloud services.
- Protect personal information by default.

## Core principles

1. **Accuracy over embellishment.** Never invent experience, qualifications, dates, or accomplishments.
2. **Evidence-backed claims.** Resume content should be traceable to career records and supporting evidence.
3. **User control.** The user approves changes and final resume content.
4. **Privacy first.** Personal career data is not part of the public template.
5. **Reproducibility.** Generated applications should preserve their source records and configuration.
6. **Modularity.** Output profiles, parsers, matching logic, and exporters can evolve independently.
7. **Offline capability.** Core operations should remain usable without external services.

## Current capabilities

- Local workspace initialization and validation.
- Read-only environment and workspace diagnostics.
- Structured YAML career records and evidence references.
- Guided record creation and stable record identifiers.
- JSON Schema validation and cross-record reference checks.
- Job posting import and requirement analysis.
- Evidence-based matching with explicit user review.
- Approved-content selection for individual applications.
- Configurable resume profiles and section layouts.
- Markdown, DOCX, and PDF generation.
- Reviewable content tailoring with original, suggested, and custom wording.
- Output integrity checks and artifact fingerprints.
- Content-quality warnings and cross-format comparison.
- Human review decisions tied to generated artifact fingerprints.
- Privacy exclusions and automated GitHub Actions CI.

## Career record types

| Record | Identifier prefix |
| --- | --- |
| Employment | EMP |
| Achievements | ACH |
| Education | EDU |
| Certifications | CERT |
| Skills | SKL |
| Projects | PRJ |
| Volunteer experience | VOL |
| Evidence | EVD |

## Planned capabilities

| Capability | Stage |
| --- | --- |
| Repository foundation and validation | Phase 1 |
| Master career database | Phase 2 |
| Job posting import and analysis | Phase 3 |
| Evidence-based matching | Phase 4 |
| Resume generation | Phase 5 |
| Application history and reproducibility | Phase 6 |
| Optional AI and interactive experience | Phase 7 |

## Technology

- Python 3.11+
- YAML for human-editable records
- JSON Schema for validation
- pytest for automated testing
- Ruff for code quality
- GitHub Actions for CI
- Local filesystem storage

AI is optional and is not required for core functionality.

## Getting started

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

Initialize your workspace:

```bash
resumeforge init
```

Check the local environment and workspace:

```bash
resumeforge doctor
```

The diagnostic command checks the active Python runtime, required dependencies, workspace structure, profile presence, JSON Schemas, and directory permissions.

Diagnostics are read-only and do not inspect or display personal career records.

Add career records:

```bash
resumeforge add employment
resumeforge add achievement
resumeforge add education
```

Browse records:

```bash
resumeforge list
resumeforge show EMP-001
```

Validate career data:

```bash
resumeforge validate
```

Validation checks career records, their schemas, dates, and cross-record references. It is separate from the environment and workspace checks performed by `doctor`.

See [Getting Started](docs/getting-started.md) and the [Career Database Guide](docs/career-database.md).

## Privacy

The public repository is a reusable template, not a place to store personal career information.

Use GitHub's **Use this template** feature to create your own private career repository.

Personal records, evidence, job postings, applications, and generated resumes are excluded from Git tracking by default.

Read [Privacy and Security](docs/privacy-and-security.md) before entering personal information.

## Project documentation

- [Architecture](docs/architecture.md)
- [Data Model](docs/data-model.md)
- [Career Database Guide](docs/career-database.md)
- [Getting Started](docs/getting-started.md)
- [Development Guide](docs/development.md)
- [Privacy and Security](docs/privacy-and-security.md)
- [Contributing](CONTRIBUTING.md)
- [Tailoring](docs/phase-5d-tailoring.md)
- [Generation Review and Quality Assurance](docs/phase-5e-review.md)

## Licensing

Software and executable code are licensed under the MIT License.

Documentation and written guidance are licensed under Creative Commons Attribution 4.0 International (CC BY 4.0).

See [LICENSE](LICENSE) and [LICENSE-DOCS.md](LICENSE-DOCS.md).

## Project status

ResumeForge Phases 1–5 establish the career database, job analysis,
evidence-based matching, resume generation, tailoring, and generation review
workflows.

The project is designed as a local-first foundation. Application history,
reproducibility improvements, and optional AI capabilities remain future work.

The public repository contains synthetic examples and reusable templates.
Personal career records and generated application data belong in a private
workspace.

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

## Planned capabilities

| Capability | Planned stage |
| --- | --- |
| Repository foundation and validation | Phase 1 |
| Structured career portfolio | Phase 2 |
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
- GitHub Actions for CI
- Local filesystem storage

AI is optional and is not required for core functionality.

## Getting started

Install ResumeForge in a virtual environment:

```bash
python -m venv .venv
```

Activate it, then install the development dependencies:

```bash
python -m pip install -e ".[dev]"
```

Initialize your workspace:

```bash
resumeforge init
```

Validate it:

```bash
resumeforge validate
```

You can also run the application through Python:

```bash
python -m resumeforge --help
```

See [Getting Started](docs/getting-started.md) for detailed instructions.

## Privacy

The public repository is a reusable template, not a place to store personal career information.

Use GitHub's **Use this template** feature to create your own repository. Choose **Private** visibility for your personal career portfolio.

The project excludes personal records, evidence, job applications, and generated resumes from Git tracking by default.

Read [Privacy and Security](docs/privacy-and-security.md) before entering personal information.

## Project documentation

- [Architecture](docs/architecture.md)
- [Data Model](docs/data-model.md)
- [Getting Started](docs/getting-started.md)
- [Development Guide](docs/development.md)
- [Privacy and Security](docs/privacy-and-security.md)
- [Contributing](CONTRIBUTING.md)

## Licensing

Software and executable code are licensed under the MIT License.

Documentation and written guidance are licensed under Creative Commons Attribution 4.0 International (CC BY 4.0).

See [LICENSE](LICENSE) and [LICENSE-DOCS.md](LICENSE-DOCS.md).

## Project status

ResumeForge is in its initial foundation stage. Interfaces and data structures may change as the project develops.

The initial release is focused on local initialization, structured records, and validation. Job analysis and resume generation are planned for later phases.

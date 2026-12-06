# ResumeForge Architecture

## 1. Purpose

ResumeForge is a privacy-first, local-first career portfolio and resume generation system.

Its purpose is to maintain a structured, authoritative record of a person's professional history and use that information to generate accurate, targeted application documents.

The architecture separates:

1. Master career information.
2. Job posting requirements.
3. Qualification and evidence matching.
4. Resume content selection.
5. Resume output generation.
6. Application history and reproducibility.

This separation prevents an individual resume from becoming the source of truth for a person's career history.

## 2. Architectural Principles

### 2.1 Master career record

The master career database is the authoritative source for career information.

Individual resumes are generated outputs. They must not overwrite or modify the source career records.

### 2.2 Accuracy and traceability

Every generated career claim should be traceable to one or more source records.

ResumeForge must never invent:

- Employment history.
- Job titles.
- Employment dates.
- Education.
- Certifications.
- Skills or proficiency.
- Accomplishments.
- Quantifiable results.
- Responsibilities.
- Professional experience.

Wording may be improved for clarity and relevance, but the factual meaning must remain unchanged.

### 2.3 User control

The user remains responsible for approving career information and final application documents.

Automated analysis may recommend content, identify gaps, or propose revisions. It must not silently change the master career database.

### 2.4 Privacy by default

Personal career information is private by default.

The public GitHub repository serves as a reusable template. It must contain only synthetic examples and non-personal project information.

A user should create a private repository from the template for their own career data.

### 2.5 Local-first operation

Core functionality must operate locally without requiring:

- Internet connectivity.
- An AI provider.
- A subscription.
- A remote database.
- A hosted application.

External services may be supported later through optional integrations.

### 2.6 Modular design

Job parsing, requirement matching, selection, and document generation should be independent modules.

New job formats and resume output profiles should be added without restructuring the career database.

### 2.7 Reproducibility

Generated application documents should retain enough information to identify the source data, selected records, output profile, and generator version used to produce them.

## 3. High-Level Architecture

```text
                         USER
                          |
                          v
                  CLI / Future GUI
                          |
                          v
                 Application Services
                          |
          +---------------+---------------+
          |               |               |
          v               v               v
     Career Data      Job Analysis     Application
      Management        Services        Management
          |               |               |
          v               v               v
     Record Store    Requirement       Application
     and Validator    Extraction        History
          |               |               |
          +---------------+---------------+
                          |
                          v
                  Selection Engine
                          |
                          v
                  Resume Generator
                          |
          +---------------+---------------+
          |               |               |
          v               v               v
        DOCX             PDF           Markdown
```

The diagram represents the intended system architecture. Not all components have been implemented yet.

## 4. Current Repository Structure

```text
ResumeForge/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── workflows/
│   └── pull_request_template.md
│
├── config/
│   ├── settings.yaml
│   ├── privacy.yaml
│   └── output_profiles.yaml
│
├── data/
│   ├── personal/
│   │   └── profile.yaml
│   │
│   ├── career/
│   │   ├── employment/
│   │   ├── achievements/
│   │   ├── education/
│   │   ├── certifications/
│   │   ├── skills/
│   │   ├── projects/
│   │   └── volunteer/
│   │
│   └── evidence/
│
├── job-postings/
│   ├── incoming/
│   └── analyzed/
│
├── applications/
│
├── output/
│
├── profiles/
│
├── src/
│   └── resumeforge/
|       ├── schemas/
│       |   ├── profile.schema.json
│       |   ├── employment.schema.json
│       |   ├── achievement.schema.json
│       |   ├── education.schema.json
│       |   ├── certification.schema.json
│       |   ├── skill.schema.json
│       |   ├── project.schema.json
│       |   ├── volunteer.schema.json
│       |   └── evidence.schema.json
|       |
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── initialization.py
│       ├── paths.py
│       ├── validation.py
│       ├── records.py
│       └── record_store.py
│
├── templates/
│
├── tests/
│   ├── fixtures/
│   ├── unit/
│   ├── integration/
│   ├── test_cli.py
│   ├── test_initialization.py
│   ├── test_validation.py
│   └── test_records.py
│
├── docs/
│   ├── architecture.md
│   ├── career-database.md
│   ├── data-model.md
│   ├── getting-started.md
│   ├── development.md
│   └── privacy-and-security.md
│
├── scripts/
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── LICENSE-DOCS.md
├── README.md
└── pyproject.toml
```

The repository structure is expected to evolve as functionality is added.

## 5. Career Database

### 5.1 Overview

The career database stores structured information in individual YAML files.

Each record has a stable identifier, a schema version, a verification state, and a privacy classification.

Implemented record types:

| Record | Prefix | Purpose |
| --- | --- | --- |
| Employment | EMP | Employment history and positions |
| Achievement | ACH | Accomplishments and measurable results |
| Education | EDU | Education and academic credentials |
| Certification | CERT | Certifications and professional credentials |
| Skill | SKL | Professional and technical skills |
| Project | PRJ | Professional and personal projects |
| Volunteer | VOL | Volunteer and community experience |
| Evidence | EVD | Supporting documents and references |

### 5.2 Record storage

Each record is stored independently.

Example:

```text
data/
└── career/
    └── employment/
        ├── emp-001.yaml
        └── emp-002.yaml
```

This design supports:

- Individual record updates.
- Version control.
- Stable cross-references.
- Simple validation.
- Human-readable data.
- Future import and export capabilities.

### 5.3 Record identifiers

Identifiers are generated automatically.

Examples:

- EMP-001
- ACH-001
- EDU-001
- CERT-001
- SKL-001
- PRJ-001
- VOL-001
- EVD-001

IDs should remain stable even if record descriptions change.

Identifiers must not be reused after a record is retired or deleted.

### 5.4 Verification

Every record has a verification status.

| Status | Meaning |
| --- | --- |
| unverified | Not yet reviewed or confirmed |
| user_confirmed | Reviewed and confirmed by the user |
| evidence_supported | Supporting evidence is associated with the record |

An unverified record is not automatically false.

Evidence association does not automatically establish that every claim in a record is independently verified. The user remains responsible for confirming its accuracy.

### 5.5 Privacy classifications

Every record has a privacy classification.

| Classification | Meaning |
| --- | --- |
| private | Personal information not approved for sharing |
| shareable | Information approved for appropriate professional use |
| restricted | Potentially confidential or sensitive information |

Future selection and export services must respect these classifications.

Restricted records must not be included in generated resumes or external AI requests without explicit authorization.

## 6. Record Relationships

Records use stable identifiers to reference one another.

Examples:

```text
Employment
   |
   +---- Achievement
   |        |
   |        +---- Evidence
   |
   +---- Project
            |
            +---- Evidence
```

Supported relationships include:

- Employment to achievements.
- Achievements to employment.
- Achievements to evidence.
- Projects to employment.
- Projects to evidence.
- Skills to evidence.
- Volunteer experience to achievements.
- Evidence to supported records.

The validation system checks that referenced record IDs exist.

Future versions may introduce more formal relationship definitions and relationship-specific validation.

## 7. Job Posting Analysis

### Planned component

The job posting analyzer will accept:

- Pasted job descriptions.
- TXT files.
- Markdown files.
- PDF files.
- DOCX files.
- Accessible job posting URLs.
- Manually entered requirements.

Original job postings will be preserved.

Each posting will receive an application identifier and a record of its source and import date.

### Requirement extraction

The analyzer will identify:

- Required qualifications.
- Preferred qualifications.
- Education requirements.
- Certifications.
- Technical skills.
- Professional skills.
- Responsibilities.
- Experience requirements.
- Employment conditions.
- Special application instructions.

Each extracted requirement will receive a stable identifier.

The original job announcement remains authoritative. Automated extraction is a convenience, not a replacement for reviewing the announcement.

## 8. Qualification Matching

### Planned component

The matching engine will compare job requirements against the master career database.

Possible match classifications:

| Classification | Meaning |
| --- | --- |
| Strong evidence | Relevant records directly support the requirement |
| Supporting evidence | Records provide related or partial support |
| Clarification needed | Potentially relevant experience needs additional information |
| No documented evidence | No matching evidence is currently recorded |
| Confirmed gap | The user has reviewed and confirmed the qualification is not met |

Missing data must never automatically become a confirmed qualification gap.

Matching must retain the source record identifiers supporting each result.

AI may assist with semantic interpretation in future versions, but deterministic matching must remain available.

## 9. Resume Selection and Generation

### Planned component

The selection engine will recommend relevant career records for an individual application.

The user will be able to:

- Include or exclude records.
- Prioritize achievements.
- Reorder experience.
- Select relevant skills.
- Select education and certifications.
- Review proposed wording.
- Approve the final content.

The generator will produce documents using a selected output profile.

Initial profiles:

- USAJobs.
- Corporate.
- Technical.
- General.

Future profiles may support academic CVs and specialized industries.

Supported output formats:

- DOCX.
- PDF.
- Markdown.

Formatting limits, page counts, and required fields will be configurable by output profile.

No universal resume page limit should be hardcoded into the core generator.

## 10. Application History and Reproducibility

### Planned component

Each application should preserve its own history.

Example:

```text
applications/
└── 2026/
    └── APP-001/
        ├── job-posting.md
        ├── requirements.yaml
        ├── matching-report.yaml
        ├── selections.yaml
        ├── resume-manifest.yaml
        ├── resume.docx
        ├── resume.pdf
        └── review.md
```

A resume manifest should record:

- Application ID.
- Original job posting reference.
- Job posting revision.
- Career database Git commit.
- Selected record IDs.
- Output profile and version.
- Generator version.
- Generation timestamp.
- Human approval status.

This allows the user to understand which information was used to produce a particular application document.

## 11. Command-Line Interface

The CLI is the initial user interface.

### Implemented commands

```bash
resumeforge init
resumeforge validate

resumeforge add employment
resumeforge add achievement
resumeforge add education
resumeforge add certification
resumeforge add skill
resumeforge add project
resumeforge add volunteer
resumeforge add evidence

resumeforge list
resumeforge list employment

resumeforge show EMP-001
```

### Planned commands

```bash
resumeforge edit EMP-001
resumeforge archive EMP-001
resumeforge import-job ./job.txt
resumeforge analyze-job APP-001
resumeforge match APP-001
resumeforge review APP-001
resumeforge generate APP-001 --profile usajobs
```

The CLI should remain usable independently of any future graphical interface.

## 12. AI Integration

### Planned component

AI integration will be optional and provider-independent.

The architecture should support:

- Local language models.
- Optional cloud AI providers.
- Provider adapters.
- Configurable AI availability.
- User-controlled external processing.
- Deterministic fallback behavior.

AI may assist with:

- Job requirement interpretation.
- Semantic skill matching.
- Resume wording suggestions.
- Identifying potentially relevant accomplishments.
- Clarification prompts.

AI must not:

- Invent career facts.
- Modify source records without approval.
- Automatically assign unearned proficiency.
- Treat missing information as proof of inexperience.
- Send private information externally without explicit authorization.

Core ResumeForge functionality must not depend on AI.

## 13. Security and Privacy

Security is part of the architecture, not an optional feature.

Key requirements:

1. Personal career records are private by default.
2. Public template data must be synthetic.
3. Supporting documents remain in private local storage.
4. Generated resumes are excluded from public repositories.
5. External AI processing requires explicit consent.
6. Restricted records require special handling.
7. Git exclusions are supplemented by privacy checks.
8. Existing Git history must be reviewed before publishing.
9. Credentials and tokens must never be stored in career records.
10. Export operations must honor privacy classifications.

The application should never assume that a file is safe to publish simply because it is located in a particular directory.

## 14. Testing Strategy

Testing is organized into several layers.

### Unit tests

Test individual functions and modules:

- Record ID generation.
- YAML loading and saving.
- Schema validation.
- Date validation.
- Duplicate detection.
- Reference validation.
- Data parsing.
- Privacy classification handling.

### Integration tests

Test complete workflows:

- Workspace initialization.
- Interactive record creation.
- Record retrieval.
- Record validation.
- Cross-record references.
- Job posting import.
- Requirement matching.
- Resume generation.

### Privacy tests

Test that:

- Personal directories are ignored by Git.
- Public synthetic fixtures remain available.
- Generated outputs are not tracked.
- Restricted records cannot be included in exports without authorization.
- External AI processing is disabled unless configured and approved.

### Continuous integration

GitHub Actions should run:

- Supported Python versions.
- Automated tests.
- Ruff linting.
- Formatting checks.
- Schema validation.
- Privacy checks.

Tests should not require real personal information.

## 15. Development Roadmap

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Repository foundation, packaging, validation, CI, privacy | Implemented |
| 2 | Master career database and record management | Implemented for initial testing |
| 3 | Job posting import and requirement analysis | Planned |
| 4 | Evidence-based qualification matching | Planned |
| 5 | Resume generation and output profiles | Planned |
| 6 | Application history and reproducibility | Planned |
| 7 | Optional AI and interactive experience | Planned |

Each phase should produce a usable, independently testable increment.

## 16. Architectural Decisions

The following decisions guide future development.

| Decision | Choice |
| --- | --- |
| Primary language | Python |
| Initial interface | CLI |
| Career data format | YAML |
| Validation | JSON Schema |
| Database | Local structured files initially |
| Version history | Git plus application manifests |
| AI | Optional and provider-independent |
| Default operation | Offline/local-first |
| Primary output formats | DOCX, PDF, Markdown |
| Personal data storage | Private local repository |
| Public template data | Synthetic examples only |
| Source of truth | Master career database |

## 17. Future Considerations

The architecture should leave room for:

- Interactive graphical interfaces.
- Local database backends if file-based storage becomes limiting.
- Additional resume output profiles.
- Academic CV generation.
- International resume conventions.
- Professional portfolio generation.
- Importing existing resumes.
- Exporting career records.
- Additional evidence types.
- More advanced matching and reporting.

These additions should preserve the core separation between factual career records and generated application documents.

---

## Conclusion

ResumeForge is designed to be more than a resume builder.

It is a long-term, version-controlled career portfolio that helps people preserve their professional history, identify relevant experience, and produce accurate application documents.

The master career database remains the source of truth. Job analysis, matching, and generation operate on that data without silently changing it.

The guiding principle is simple:

**Build an accurate record of the career first. Generate the resume second.**

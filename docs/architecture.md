# Architecture

## Design approach

ResumeForge uses a modular, local-first architecture.

The master career portfolio is the authoritative source of career information. Individual applications are separate records that reference the master portfolio without modifying it.

## Major components

### Core

Responsible for:

- Loading structured records.
- Resolving project paths.
- Validating data.
- Managing application configuration.
- Tracking record identifiers and versions.

### Career database

Stores:

- Personal profile.
- Employment history.
- Achievements.
- Skills.
- Education.
- Certifications.
- Projects.
- Volunteer and leadership experience.

### Job analysis

Will eventually:

- Import job postings.
- Preserve original posting content.
- Extract individual requirements.
- Assign stable requirement identifiers.
- Separate required and preferred qualifications.

### Matching engine

Will eventually:

- Compare job requirements with career records.
- Identify supporting evidence.
- Identify partial matches.
- Identify gaps and clarification needs.
- Produce a reviewable matching report.

### Selection

Will allow the user to:

- Select relevant experience.
- Prioritize accomplishments.
- Choose skills and credentials.
- Approve proposed wording.
- Reject unsupported claims.

### Generation

Will eventually provide:

- Markdown output.
- DOCX output.
- PDF output.
- USAJobs-specific output.
- Corporate and technical profiles.
- Additional extensible output profiles.

### Application management

Will preserve:

- Original job posting.
- Requirement analysis.
- Matching report.
- Selected career record identifiers.
- Output profile and version.
- Generation manifest.
- Approval state.
- Generated files.

## Data flow

```text
Master Career Portfolio
          |
          v
    Job Posting
          |
          v
 Requirement Analysis
          |
          v
 Evidence Matching
          |
          v
  User Review and Selection
          |
          v
  Resume Generation
          |
          v
 Application Archive
```

The master portfolio remains unchanged during this process.

## AI architecture

AI is an optional future capability.

The core system must not depend on an AI provider. Provider adapters will be isolated from the deterministic application logic.

AI-generated suggestions must:

- Identify their source records.
- Preserve factual meaning.
- Require user approval.
- Never silently modify master records.
- Respect external-processing consent settings.

## Configuration

Project defaults live in `config/`.

Personal career records live in `data/`.

Application-specific history lives in `applications/`.

Generated output lives in `output/`.

Private directories are excluded from Git tracking by default.

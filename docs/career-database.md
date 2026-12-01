# Career Database Guide

## Purpose

The ResumeForge career database is the authoritative record of a person's professional history.

It stores factual career information independently from any particular resume or job application.

## Record types

| Type | ID prefix | Storage |
| --- | --- | --- |
| Employment | EMP | data/career/employment/ |
| Achievement | ACH | data/career/achievements/ |
| Education | EDU | data/career/education/ |
| Certification | CERT | data/career/certifications/ |
| Skill | SKL | data/career/skills/ |
| Project | PRJ | data/career/projects/ |
| Volunteer | VOL | data/career/volunteer/ |
| Evidence | EVD | data/evidence/ |

Each record is stored in its own YAML file.

For example:

`data/career/employment/emp-001.yaml`

## Adding records

ResumeForge provides an interactive entry process.

```bash
resumeforge add employment
resumeforge add achievement
resumeforge add education
resumeforge add certification
resumeforge add skill
resumeforge add project
resumeforge add volunteer
resumeforge add evidence
```

The application assigns the next available ID and validates the record before saving.

Press Enter to accept an optional default. Required fields must be completed.

Use Ctrl+C to cancel an interactive entry.

## Viewing records

List all records:

```bash
resumeforge list
```

List one category:

```bash
resumeforge list employment
```

Display an individual record:

```bash
resumeforge show EMP-001
```

## Record identifiers

Identifiers are stable references, not descriptions.

Do not reuse an ID after deleting or archiving a record.

If a record is renamed or its description changes, preserve its existing ID.

## Verification states

| State | Meaning |
| --- | --- |
| unverified | Not yet reviewed or confirmed |
| user_confirmed | Reviewed and confirmed by the user |
| evidence_supported | Supporting evidence is associated with the record |

Verification describes the state of the record, not the user's value or qualifications.

## Privacy classifications

| Classification | Meaning |
| --- | --- |
| private | Personal information not approved for sharing |
| shareable | Information approved for appropriate professional use |
| restricted | Potentially confidential or sensitive information |

Restricted information must not be included in public resumes or external AI processing without explicit review and authorization.

## Record relationships

Records reference one another through stable IDs.

Examples:

- An achievement can reference an employment record.
- An achievement can reference evidence.
- A project can reference related employment records.
- A skill can reference evidence.
- Evidence can identify the records it supports.

Referenced records must exist for workspace validation to pass.

## Dates

Dates use the `YYYY-MM` format.

For example:

- `2021-04`
- `2024-11`

Use `null` when an optional date is unknown or does not apply.

Do not invent dates to fill missing information.

## Validation

Run:

```bash
resumeforge validate
```

Validation checks:

- Required fields and data types.
- Record ID formats.
- Duplicate record IDs.
- Date ordering.
- References to other records.
- Supported record schemas.

A missing optional field is not automatically a validation error.

## Manual editing

YAML files can be edited directly in a text editor.

After editing, run:

```bash
resumeforge validate
```

Always preserve the record ID and schema version.

## Evidence handling

Evidence records describe supporting material. They do not require the underlying document to be copied into a resume.

Use local file references for evidence stored in the private evidence directory.

Only retain documents you are authorized to possess.

## Important limitations

This initial database version does not yet provide:

- Interactive editing of existing records.
- Record deletion or archival.
- Automatic evidence-file verification.
- Automatic proficiency assessment.
- Job requirement matching.
- Resume generation.

Those capabilities are planned for later phases.

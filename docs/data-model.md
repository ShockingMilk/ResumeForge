# Data Model

## Design principles

ResumeForge stores career facts separately from the wording used in an individual resume.

Every major record receives a stable identifier. These identifiers allow future matching reports and application manifests to refer to specific source records.

## Personal profile

The profile stores general information such as:

- Display name.
- Contact information.
- Professional summary.
- Target roles.
- Industry preferences.

The profile is not intended to contain an entire career history.

## Employment records

Each employment record represents one position or engagement.

Example identifier:

`EMP-001`

Employment records should capture:

- Employer.
- Job title.
- Location.
- Start and end dates.
- Current employment status.
- Hours per week, where relevant.
- Responsibilities.
- Related accomplishment identifiers.
- Verification status.
- Privacy classification.

Dates use the `YYYY-MM` format.

## Achievement records

Each achievement represents a specific accomplishment, contribution, improvement, or result.

Example identifier:

`ACH-001`

Achievement records may include:

- Title.
- Summary.
- Date or date range.
- Related employment record.
- Skills.
- Technologies.
- Outcomes.
- Evidence identifiers.
- Verification status.
- Privacy classification.

The same achievement may eventually have multiple approved descriptions for different audiences. Those descriptions must remain factually equivalent and reference the same underlying achievement.

## Verification states

| State | Meaning |
| --- | --- |
| `unverified` | The record has not been reviewed or confirmed. |
| `user_confirmed` | The user has reviewed and confirmed the information. |
| `evidence_supported` | Supporting evidence has been associated with the record. |

An unverified record is not automatically false. It simply requires review.

## Privacy classifications

| Classification | Meaning |
| --- | --- |
| `private` | Personal information that should not be shared without review. |
| `shareable` | Information approved for appropriate professional use. |
| `restricted` | Information that may contain confidential or sensitive details. |

## Evidence

Evidence is stored separately from career records.

Examples include:

- Performance reviews.
- Project documentation.
- Training certificates.
- Public project links.
- Redacted work samples.
- Personal notes supporting a claim.

The system should reference evidence by identifier rather than copying confidential documents into generated resumes.

## Future expansion

Planned record types include:

- Education.
- Certifications.
- Skills.
- Projects.
- Volunteer experience.
- Leadership.
- Awards.
- Publications.

Each new record type should have a documented schema and validation tests.

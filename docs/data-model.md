# Data Model

## Design principles

ResumeForge stores career facts separately from resume wording.

Each major record receives a stable identifier. Applications and future matching reports can reference these identifiers without copying the original career record.

## Personal profile

The personal profile stores:

- Display name.
- Contact information.
- Professional summary.
- Target roles.
- Industry preferences.

The profile is not intended to contain an entire career history.

## Employment

Employment records represent positions or engagements.

They include:

- Employer.
- Job title.
- Location.
- Start and end dates.
- Current employment status.
- Hours per week.
- Responsibilities.
- Related achievement identifiers.
- Verification status.
- Privacy classification.

Example ID: `EMP-001`.

## Achievements

Achievement records represent specific accomplishments, contributions, improvements, or results.

They include:

- Title.
- Summary.
- Date or date range.
- Related employment.
- Skills.
- Technologies.
- Outcomes.
- Evidence references.
- Verification status.
- Privacy classification.

Example ID: `ACH-001`.

Different resume descriptions may eventually reference the same underlying achievement. They must remain factually equivalent.

## Education

Education records represent formal or informal educational experience.

They may include:

- Institution.
- Credential.
- Field of study.
- Dates.
- Completion status.
- Description.

Example ID: `EDU-001`.

## Certifications

Certification records include:

- Certification name.
- Issuer.
- Issue date.
- Expiration date.
- Credential identifier.
- Credential URL.
- Status.

Example ID: `CERT-001`.

An expired certification must not be represented as currently active.

## Skills

Skills are independent records rather than merely words copied from an individual resume.

They may include:

- Skill name.
- Category.
- Self-assessed proficiency.
- Years of experience.
- Last-used date.
- Supporting evidence.

Example ID: `SKL-001`.

Proficiency levels are descriptive user-entered information, not automatically assessed by ResumeForge.

## Projects

Projects can represent:

- Professional projects.
- Personal projects.
- Open-source contributions.
- Technical implementations.
- Research and development.

They may reference related employment, skills, technologies, outcomes, and evidence.

Example ID: `PRJ-001`.

## Volunteer experience

Volunteer records capture community service, leadership, and unpaid professional experience.

They may include:

- Organization.
- Role.
- Dates.
- Hours per week.
- Responsibilities.
- Related achievements.

Example ID: `VOL-001`.

## Evidence

Evidence records describe supporting documents or references.

Examples:

- Performance reviews.
- Certificates.
- Project documentation.
- Public project links.
- Redacted work samples.

Example ID: `EVD-001`.

Evidence files themselves remain in private local storage. Evidence metadata references records by ID.

## Verification states

| State | Meaning |
| --- | --- |
| `unverified` | Not yet reviewed or confirmed |
| `user_confirmed` | Reviewed and confirmed by the user |
| `evidence_supported` | Supporting evidence is associated with the record |

An unverified record is not automatically false.

## Privacy classifications

| Classification | Meaning |
| --- | --- |
| `private` | Personal information not approved for sharing |
| `shareable` | Information approved for appropriate professional use |
| `restricted` | Information that may contain confidential or sensitive details |

## Dates

Dates use `YYYY-MM` format.

Unknown optional dates use `null`. ResumeForge must not invent dates to fill missing information.

## Relationships

Records reference other records through stable identifiers.

Examples:

- Employment can reference achievements.
- Achievements can reference employment and evidence.
- Projects can reference employment and evidence.
- Skills can reference evidence.
- Evidence can reference supported records.

Workspace validation checks that referenced IDs exist.

## Future record types

Additional records may include:

- Awards.
- Publications.
- Professional memberships.
- Training.
- Languages.
- Leadership appointments.

New types should have documented schemas and automated tests.

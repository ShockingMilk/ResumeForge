# Privacy and Security

## Default position

ResumeForge is designed to hold sensitive personal and professional information.

The personal career repository and workspace should be private.

The public template must never contain real user career records, application history, generated resumes, or private evidence.

## Repository visibility

Use GitHub's **Use this template** feature to create an independent personal repository.

Select Private visibility.

Do not use a public fork as the personal career repository.

## Git exclusions

The repository `.gitignore` excludes personal and generated workspace data, including:

- Personal profile data.
- Employment records.
- Achievement records.
- Evidence files.
- Incoming and analyzed job postings.
- Application history.
- Generated resumes and other output.
- Generation-input bundles.

These protections are intended to prevent accidental future additions. They are not a substitute for reviewing Git status and repository contents before committing or publishing.

## Git history warning

Git records committed content in repository history.

Adding a file to `.gitignore` does not remove an earlier commit.

If sensitive information is committed:

1. Stop pushing additional changes.
2. Determine whether the information was exposed remotely.
3. Remove the sensitive content from the repository and its history using an appropriate history-rewriting procedure.
4. Rotate any exposed credentials or secrets.
5. Review forks, clones, releases, and other copies where applicable.

Deleting a file in a later commit is not sufficient to erase its earlier contents.

## Evidence handling

Evidence documents may contain:

- Employer information.
- Customer information.
- Internal system details.
- Personal contact information.
- Confidential project data.

Do not include confidential employer or customer information in public resumes, public examples, or external AI prompts.

Only retain evidence you are authorized to possess.

Evidence attachments are not automatically copied into application snapshots. Preserved workflow records may contain references to evidence files that remain outside the snapshot.

## Application history and generation bundles

Application history and generation bundles can contain sensitive information, including:

- Personal profile details.
- Employment and other career records.
- Job postings and application materials.
- Tailoring and review decisions.
- Generated resumes.
- Interview notes and application events.

Generation-input bundles are stored under the resume output directory. They contain copies of files used during generation and must be protected like the original career database.

Application snapshots preserve copies of generation bundles and generated artifacts. They are intended for historical recovery and inspection, not public distribution.

Do not assume that files under `output/` are safe to publish merely because they are generated files.

## Integrity is not confidentiality

ResumeForge uses SHA-256 fingerprints and event hash chains to detect changes to preserved files and history.

These mechanisms provide integrity checking. They do not:

- Encrypt files.
- Prevent unauthorized access.
- Prove who created or approved a file.
- Prove that the information was factually correct.
- Prevent a sufficiently privileged person from rewriting files and recalculating hashes.

Snapshots and generation bundles are ordinary local files, not encrypted archives.

Use operating-system permissions, device security, and encrypted backups to protect them.

## AI and external processing

AI functionality is optional.

Future AI integrations must:

- Explain what information would leave the local environment.
- Require explicit consent.
- Allow local-only operation.
- Avoid sending restricted evidence by default.
- Require approval before applying changes.
- Never modify master career records silently.

Core ResumeForge functionality must not depend on AI.

## Backups

A private Git repository can provide version history, but it is not a complete backup strategy.

Maintain separate backups of:

- Career records.
- Evidence files.
- Application history.
- Generation-input bundles.
- Generated documents.
- Configuration and resume profiles.

Protect backups with appropriate access controls and encryption.

A snapshot stored in the same workspace or on the same device is not a substitute for an independent backup.

## Public template data

Examples included in the public template must be synthetic.

Do not use real employment details, contact information, credentials, application history, or personal accomplishments in public test fixtures.

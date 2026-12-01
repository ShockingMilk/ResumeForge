# Privacy and Security

## Default position

ResumeForge is designed to hold sensitive personal and professional information.

The personal career repository should be private.

The public template must never contain real user career records.

## Repository visibility

Use GitHub's **Use this template** feature to create an independent personal repository.

Select Private visibility.

Do not use a public fork as the personal career repository.

## Git exclusions

The repository `.gitignore` excludes:

- Personal profile data.
- Employment records.
- Achievement records.
- Evidence files.
- Incoming job postings.
- Analyzed job postings.
- Application history.
- Generated resumes.

These protections are intended to prevent accidental future additions.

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

## AI and external processing

AI functionality is disabled by default.

Future AI integrations must:

- Explain what information would leave the local environment.
- Require explicit consent.
- Allow local-only operation.
- Avoid sending restricted evidence by default.
- Require approval before applying changes.
- Never modify master career records silently.

## Backups

A private Git repository can provide version history, but it is not a complete backup strategy.

Maintain separate backups of:

- Career records.
- Evidence files.
- Application history.
- Generated documents.

Protect backups with appropriate access controls and encryption.

## Public template data

Examples included in the public template must be synthetic.

Do not use real employment details, contact information, credentials, or personal accomplishments in public test fixtures.

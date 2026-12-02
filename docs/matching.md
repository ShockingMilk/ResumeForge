
# Requirement Matching

ResumeForge compares reviewed job requirements with the records in the master
career database. Matching is deterministic and runs locally.

The matching engine produces suggestions for human review. It does not decide
whether a person is qualified for a position.

## Workflow

1. Import a job posting.
2. Analyze the posting into structured requirements.
3. Review the requirements and correct classifications or extracted text.
4. Set the analysis status to `reviewed` after completing that review.
5. Set every requirement's `review_status` to `reviewed`.
6. Resolve any classification conflicts.
7. Run the matching engine.
8. Review the generated report and make decisions.

The matching engine does not regenerate or silently revise the requirement
analysis. It uses the reviewed analysis file as its input.

## Approval requirements

Before matching can run, the analysis must meet all of these conditions:

- `analysis_status` must be `reviewed`.
- Every requirement must have `review_status: reviewed`.
- No requirement may have `classification_conflict: true`.
- The analysis version must be supported by the matching engine.

For example, the relevant portion of an approved analysis looks like this:

```yaml
analysis_version: 3
job_id: example-job
analysis_status: reviewed

requirements:
  - requirement_id: REQ-EXAMPLE
    text: Windows Server administration experience
    classification: required
    category: technical_skill
    categories:
      - technical_skill
    skill_tags:
      - windows_server
      - windows
    review_status: reviewed
    classification_conflict: false
```

Only mark an analysis as reviewed after checking the extracted requirements.
The approval status is a human decision, not an automated confidence score.

## Matching classifications

Each requirement receives one overall match classification.

| Classification | Meaning |
| --- | --- |
| `strong` | One or more verified records provide a strong textual or skill-tag match. |
| `partial` | One or more verified records provide some relevant support, but the match is weaker. |
| `potential` | Relevant records exist, but their verification status does not support a stronger classification. |
| `insufficient` | No supporting records were found in the current career database. |

These classifications describe the available records, not the person's actual
qualifications.

### Important distinction: insufficient is not a confirmed gap

An `insufficient` result means ResumeForge did not find supporting information
in the current database.

It does not mean:

- The person lacks the skill.
- The person has no relevant experience.
- The person is unqualified.
- The requirement should be omitted from an application.

The information may exist outside ResumeForge, may not have been entered yet,
or may be recorded using terminology the matching engine does not recognize.

Only a human reviewer can determine whether a requirement is genuinely unmet.

## Verification and privacy

### Verification status

Unverified career records are limited to `potential` matches.

Records with a supported verification status can be considered for `strong`
or `partial` classifications, depending on the matching score.

A record's verification status should reflect the quality of its underlying
information. ResumeForge does not independently prove that a user-confirmed
statement is true.

### Privacy status

Records marked `restricted` are excluded from matching.

Private records can be used by the local matching engine. Their presence in
a local match report does not make them suitable for a public repository,
public demonstration, or external submission.

Review the privacy of reports before sharing or committing them.

## Evidence associations

Evidence records can be associated with career records through:

- A career record's `evidence_ids`.
- An evidence record's `supports_record_ids`.

The matching report can include the associated evidence IDs to help a reviewer
trace a suggested match back to its supporting material.

Evidence is supporting material, not a qualification by itself. A document
reference does not automatically prove every statement associated with a
career record.

## Matching behavior and limitations

The current engine uses deterministic text normalization, token overlap,
skill-tag aliases, category compatibility, and verification status.

It is designed to be repeatable: the same reviewed analysis and career records
should produce the same matching decisions.

The engine does not currently:

- Understand every synonym or equivalent job title.
- Reliably interpret context or nuanced responsibility levels.
- Verify the number of years required by a posting.
- Determine whether a certification is equivalent to another credential.
- Independently validate the truth of career records.
- Decide whether a person is qualified for a job.
- Create or confirm qualification gaps.
- Use an AI provider or transmit career data externally.

For example, a requirement for three years of Windows Server administration
may match a Windows Server skill record. That match does not independently
verify that the person has three years of qualifying experience. Review the
dates, responsibilities, and evidence in the underlying records.

## Running the matching engine

From the ResumeForge project directory:

```bash
python -m resumeforge.matching --help
```

Match a reviewed posting:

```bash
python -m resumeforge.matching match JOB_ID
```

Display a report:

```bash
python -m resumeforge.matching show JOB_ID
```

Specify a project directory:

```bash
python -m resumeforge.matching --root /path/to/ResumeForge match JOB_ID
```

Replace an existing report only when explicitly requested:

```bash
python -m resumeforge.matching match JOB_ID --overwrite
```

The engine does not overwrite an existing report by default.

## Report location and review

Reports are saved to:

```text
job-postings/
└── matches/
    └── JOB_ID.yaml
```

A report contains:

- The job posting metadata.
- The source analysis version and review status.
- The matching policy applied.
- Summary counts for each classification.
- Each requirement and its classification.
- Supporting career record IDs.
- Associated evidence IDs.
- Match reasons and matched terms or tags.
- A pending user decision and notes field.

New reports are marked:

```yaml
review_status: needs_user_review
```

Each requirement begins with:

```yaml
user_decision: pending
```

A generated report is not an approved resume, an application, or a final
qualification assessment. Review its contents before using it in later stages.

## Data protection

The matching engine reads career records and the reviewed job analysis. It
writes a separate matching report.

It must not modify master career records.

Keep real career records, job postings, matching reports, and generated
resumes in a private repository or other appropriately protected local storage.
Public examples and automated tests should use synthetic data only.

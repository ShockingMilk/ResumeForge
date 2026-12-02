# Resume Generation

ResumeForge generates job-specific resumes from approved career records.

The master career database is authoritative. Resume generation never modifies
master records.

## Phase 5A capabilities

- Create a job-specific career-record selection draft.
- Review matching results and choose records for inclusion.
- Exclude records that are irrelevant to a particular application.
- Generate a Markdown resume.
- Generate a manifest recording the source records and matching information.
- Preserve the source career database and Phase 4 match report.

## Workflow

### 1. Create a selection draft

First, complete the Phase 4 matching workflow.

Then run:

```bash
python -m resumeforge.resume_generation draft JOB_ID
```

For example:

```bash
python -m resumeforge.resume_generation draft sample-systems-administrator
```

This creates:

```text
job-postings/
└── selections/
    └── sample-systems-administrator.yaml
```

The draft lists eligible career records. Records are initially marked
`pending`.

Records that did not match a job requirement are still available for
selection. A matching engine cannot be expected to recognize every useful
piece of career history.

Evidence records are not offered as resume content. Restricted records are
not offered for selection.

### 2. Review the match report

Review the Phase 4 report:

```text
job-postings/matches/JOB_ID.yaml
```

Check the requirement classifications and supporting career records.
Remember that `insufficient` means no supporting record was found in the
current database; it does not establish that the applicant lacks the
qualification.

In the selection YAML, set:

```yaml
match_report_reviewed: true
```

Only do this after reviewing the match report.

### 3. Select career records

Edit the selection YAML.

Each record has a `decision` field:

```yaml
decision: pending
```

Choose one of:

- `include`: Include the career record in the resume.
- `exclude`: Do not include the career record.
- `pending`: Decision not yet made.

Every record must have an explicit `include` or `exclude` decision before
generation.

For example:

```yaml
status: draft
match_report_reviewed: true

records:
  - record_id: SKL-001
    record_type: skill
    title: Windows Server
    decision: include
    user_notes: Relevant to the posting.

  - record_id: PRJ-001
    record_type: project
    title: Example Infrastructure Project
    decision: exclude
    user_notes: Not relevant to this application.
```

When the selection is complete, change:

```yaml
status: approved
```

The approval gate requires both:

- `match_report_reviewed: true`
- `status: approved`

It also requires every record to have an explicit decision.

### 4. Generate the resume

Run:

```bash
python -m resumeforge.resume_generation generate JOB_ID
```

Output:

```text
output/
└── resumes/
    └── JOB_ID/
        ├── resume.md
        └── manifest.yaml
```

The resume is the human-readable output.

The manifest records:

- Job ID
- Generation version
- Generation timestamp
- Source match report
- Source selection file
- Selected career record IDs
- Record types
- Verification statuses
- Associated requirement IDs
- Matching classifications
- Warnings for selected unverified records

### 5. Inspect a selection

Display the selection file:

```bash
python -m resumeforge.resume_generation show JOB_ID
```

## Overwriting output

ResumeForge does not overwrite an existing selection draft or generated
resume by default.

Use `--overwrite` only when intentionally replacing existing files:

```bash
python -m resumeforge.resume_generation draft JOB_ID --overwrite
python -m resumeforge.resume_generation generate JOB_ID --overwrite
```

## Privacy

Career records and generated resumes may contain private information.

Keep the following local and out of the public template repository:

- `data/personal/`
- `data/records/`
- `job-postings/incoming/`
- `job-postings/analyzed/`
- `job-postings/matches/`
- `job-postings/selections/`
- `output/resumes/`

The generated manifest contains record identifiers and metadata, not copies
of the underlying career records.

Review `.gitignore` and ensure these private paths are excluded from Git.

## Current limitations

Phase 5A is intentionally a foundation, not a finished resume designer.

- Markdown is the only generated format.
- The professional summary comes from the profile record.
- Resume sections use a standard ordering.
- Content is assembled from existing structured records.
- No AI rewriting or automatic factual inference occurs.
- No automatic claims are made from missing career records.
- No USAJobs-specific formatting is implemented yet.
- Human review remains necessary before submitting a resume.

Future phases will add configurable resume profiles, USAJobs formatting,
corporate and technical templates, DOCX, and PDF generation.

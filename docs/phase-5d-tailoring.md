# Phase 5D — Advanced Resume Tailoring

Phase 5D adds a deterministic, offline tailoring workflow on top of the
approved career-record selection and reviewed job-requirement priority plan.

The workflow does not modify master career records.

## Prerequisites

Before tailoring a job:

1. Import and analyze the job posting.
2. Review the extracted requirements and resolve classification conflicts.
3. Generate the Phase 4 matching report.
4. Review the matching report.
5. Create and approve the Phase 5 selection file.
6. Create and review the requirement priority plan.

Create a priority plan if one does not already exist:

```bash
python -m resumeforge.requirement_prioritization --root . draft JOB-ID
```

Edit `job-postings/priorities/JOB-ID.yaml`:

- Review every requirement.
- Set `priority` to `high`, `medium`, or `low`.
- Set every `priority_review_status` to `reviewed`.
- Set the top-level `review_status` to `reviewed`.

Requirement classification and tailoring priority are separate.
Do not change `required`, `preferred`, or `inferred` to express priority.

## Create a tailoring draft

```bash
python -m resumeforge.resume_tailoring --root . draft JOB-ID
```

This creates:

```text
job-postings/
└── tailoring/
    └── JOB-ID.yaml
```

The draft contains:

- Reviewed job requirements and their classifications and priorities.
- Career-content items extracted from approved career records.
- Deterministic relevance rankings and explanations.
- Requirement-to-content links.
- Possible redundancy and low-relevance flags.
- Requirement coverage observations.
- Conservative wording suggestions.
- Source hashes used to detect changes after draft creation.

## Review content items

Every item requires an explicit decision.

For each item, set:

```yaml
decision: include
item_review_status: reviewed
```

Or:

```yaml
decision: exclude
item_review_status: reviewed
```

For included items, choose one wording decision:

### Keep the original wording

```yaml
wording_decision: original
```

### Use the deterministic suggestion

```yaml
wording_decision: suggested
```

This option is available only when `suggested_text` contains a suggestion.

### Supply custom wording

```yaml
wording_decision: custom
approved_text: "Your reviewed wording here."
```

Custom wording must retain detected numeric and uppercase technical anchors.
This check is a safeguard, not proof that a statement is factually correct.
The user remains responsible for approving factual accuracy.

The original text is retained in the tailoring file regardless of the
wording decision.

After reviewing every item, set:

```yaml
review_status: reviewed
approval_status: approved
```

No item is included automatically.

## Validate the tailoring plan

```bash
python -m resumeforge.resume_tailoring --root . validate JOB-ID
```

Validation checks:

- Top-level review and approval.
- Explicit decisions for every content item.
- Valid record, field, and item references.
- Original content still matches the source career record.
- Career record, selection, matching report, and priority plan hashes.
- Factual anchors in selected wording.
- Continued approval of the source career-record selection.

If a source record, selection, matching report, or priority plan changes
after draft creation, create a new tailoring draft.

## Generate tailored outputs

Markdown:

```bash
python -m resumeforge.resume_tailoring --root . generate JOB-ID --profile technical
```

Multiple formats:

```bash
python -m resumeforge.resume_tailoring --root . generate JOB-ID \
  --profile technical \
  --format markdown \
  --format docx \
  --format pdf
```

The generated files are separate from ordinary resume outputs:

```text
output/
└── resumes/
    └── JOB-ID/
        ├── resume.md
        ├── resume.docx
        ├── resume.pdf
        ├── tailored-resume.md
        ├── tailored-resume.docx
        ├── tailored-resume.pdf
        └── tailoring-manifest.yaml
```

Only the requested tailored formats are created. The ordinary resume
files are not overwritten.

DOCX and PDF generation require the optional document dependencies:

```bash
python -m pip install -e ".[dev,documents]"
```

## Interpretation and safeguards

- Relevance scores indicate textual overlap, not proof of qualification.
- Priority changes ordering emphasis, not evidence strength.
- Unverified records remain unverified.
- Missing candidate content is not a confirmed qualification gap.
- Possible redundancy is flagged for review, never automatically removed.
- Excluded content cannot reappear through the tailoring generation path.
- Suggested wording is never applied without explicit approval.
- Master career records remain unchanged.
- The tailoring manifest records the approved content, source references,
  requirement priorities, generated formats, and verification warnings.

## Tests

Run the focused Phase 5D tests:

```bash
python -m pytest tests/test_phase_5d.py -v
```

Run the full test suite and quality checks:

```bash
python -m pytest
ruff check .
ruff format --check .
```

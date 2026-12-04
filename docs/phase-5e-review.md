# Phase 5E — Generation Review and Quality Assurance

## Purpose

Phase 5E adds integrity checks, content-quality checks, and a human review
workflow for generated ResumeForge documents.

The review service is separate from the ordinary and tailored generation
pipelines. It inspects generated outputs without changing career records,
approved selections, tailoring plans, or generated resumes.

Automated checks do not establish factual accuracy or suitability for a
particular application. Human review remains required.

## Implementation stages

| Stage | Scope | Implementation |
| --- | --- | --- |
| 5E-1 | Output integrity and artifact fingerprints | Implemented |
| 5E-2 | Content quality and cross-format consistency | Implemented |
| 5E-3 | Human review and approval tracking | Implemented |
| 5E-4 | Integration and regression testing | Implemented |
| 5E-5 | Documentation and release readiness | Implemented |

Local verification is required before treating the phase as complete.

## Installation

Install the development and document-generation dependencies:

```bash
python -m pip install -e ".[dev,documents]"
```

DOCX and PDF review require the optional document dependencies. Markdown
review does not require those renderers.

## Running an automated review

Run a standard generation review:

```bash
python -m resumeforge.resume_review --root . review JOB-ID
```

Run a tailored generation review:

```bash
python -m resumeforge.resume_review --root . review JOB-ID --tailored
```

Replace `JOB-ID` with the actual job posting identifier.

The command reads the generation manifest and each listed artifact. It writes
a separate `review-report.yaml` beside the manifest.

## Automated checks

### 5E-1: Output integrity

The integrity review supports:

- Standard generation manifests (`manifest.yaml`).
- Tailored generation manifests (`tailoring-manifest.yaml`).
- Markdown, DOCX, and PDF output.
- Manifest job ID and format consistency.
- Workspace-contained artifact paths.
- File existence and nonempty-file checks.
- Markdown UTF-8 decoding.
- DOCX ZIP package and document-structure validation.
- PDF signature, readability, encryption, and page-count validation.
- SHA-256 fingerprints and file-size recording.

An integrity failure prevents a successful review report from being written.

### 5E-2: Content quality

The review checks:

- Expected content against the manifest's content inventory.
- Repeated substantial lines that may indicate duplicate content.
- Excluded tailored content against the exact tailoring plan used for generation.
- Generation warnings, including unverified source records.
- Extracted text consistency across generated formats.

The content inventory is stored in the private generation manifest. It records
the text fragments used to build the generated document, so a later review
does not have to reconstruct the original output from career records that may
have changed.

Excluded-content checking uses the tailoring-plan fingerprint. If the plan
has changed since generation, the check is reported as not evaluated.

Content-quality checks are intentionally conservative:

- A missing phrase is a warning, not proof that content was omitted.
- A repeated line is a possible duplicate, not proof of an error.
- An excluded phrase found in output is a possible leak requiring inspection.
- Cross-format comparison uses extracted text and may be affected by renderer
  and text-extraction differences.
- Short or generic phrases may be skipped to avoid misleading matches.

Quality warnings do not automatically fail file integrity checks. They remain
visible for the human reviewer.

## Understanding the review report

The report records:

- Review version, timestamp, and job ID.
- Generation type.
- Source manifest path, size, and SHA-256.
- Each generated artifact's format and path.
- Artifact size and SHA-256.
- Artifact readability and validation status.
- Individual integrity and content-quality check results.
- Warnings and limitations.
- Human review status and decision, when recorded.

### Status fields

| Field | Meaning |
| --- | --- |
| `overall_status` | Whether the generated files passed integrity checks |
| `quality_status` | Whether quality checks passed without warnings |
| `user_review_status` | Whether a human review decision has been recorded |
| `human_review.decision` | `approved`, `rejected`, or `changes_requested` |

A report can have `overall_status: passed` while also having
`quality_status: passed_with_warnings`. This means the files are readable and
structurally valid, but one or more findings need human attention.

## 5E-3: Human review

Automated review always begins with a pending human review status.

After inspecting the generated resume and its report, record a decision:

```bash
python -m resumeforge.resume_review --root . record-decision JOB-ID \
  --reviewer "Your Name" \
  --decision approved \
  --notes "Reviewed content, dates, and formatting."
```

Available decisions:

- `approved`
- `rejected`
- `changes_requested`

For tailored generation, add `--tailored`:

```bash
python -m resumeforge.resume_review --root . record-decision JOB-ID \
  --tailored \
  --reviewer "Your Name" \
  --decision changes_requested \
  --notes "Review the selected experience and revise the skills section."
```

The reviewer field is a user-supplied name or identifier. ResumeForge does not
authenticate the identity of the person entering it.

The decision is recorded in `review-report.yaml`. Recording a decision does
not modify the generated resume or automatically submit an application.

### Stale-review protection

Human decisions are tied to:

- The generation manifest SHA-256.
- Every reviewed artifact's SHA-256.

If an artifact or manifest changes after review, ResumeForge refuses to record
a new decision against the stale report.

If the automated review is run again:

- An unchanged artifact set preserves the existing human decision.
- A changed artifact set resets human review to pending.
- The report records a warning when a previous human decision becomes stale.

This prevents an approval from silently carrying over to a different resume.

## Safety boundaries

The review service:

- Does not modify master career records.
- Does not modify approved selections or tailoring plans.
- Does not modify generated resume files.
- Does not rewrite or invent resume content.
- Does not treat a successful automated review as factual verification.
- Does not automatically approve a resume for submission.
- Does not authenticate the reviewer or provide a legally binding approval.

Review reports and generation manifests may contain personal career information.
They belong in the private ResumeForge workspace and must not be committed to
the public template repository.

## 5E-4: Integration and regression testing

Run the full test suite:

```bash
python -m pytest
```

Run lint and formatting checks:

```bash
ruff check .
ruff format --check .
```

The review tests cover:

- Standard and tailored manifests.
- Missing, empty, malformed, and unsafe output files.
- Markdown, DOCX, and PDF readability.
- Expected-content coverage.
- Duplicate-content warnings.
- Excluded-content checking and changed-plan behavior.
- Unverified-source warnings.
- Cross-format consistency.
- Human decisions and stale-review protection.
- Preservation of generated files during review.

The existing generation and tailoring test suites continue to exercise
selection approval, source validation, multi-format rendering, and protection
of master career records.

## 5E-5: Release readiness

Before committing the completed phase:

1. Apply the implementation changes.
2. Install `.[dev,documents]`.
3. Run the full pytest suite.
4. Run Ruff lint and formatting checks.
5. Inspect a standard review report.
6. Inspect a tailored review report.
7. Verify that a human decision is reset after an artifact changes.
8. Verify that no private career data or generated output is staged for Git.

Do not publish real career records, tailoring plans, review reports, or
generated resumes in the public repository.

## Completion criteria

Phase 5E is ready for completion when:

- All tests pass.
- Ruff checks pass.
- Standard and tailored review workflows work.
- Supported formats can be inspected.
- Content findings are reported without being misrepresented as factual
  conclusions.
- Human decisions are recorded and protected by artifact fingerprints.
- Documentation matches the implemented behavior.

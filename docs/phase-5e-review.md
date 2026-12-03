# Phase 5E — Generation Review and Quality Assurance

## Purpose

Phase 5E adds a shared quality-review service for generated ResumeForge documents.

The service is separate from the ordinary and tailored generation pipelines. It inspects generated outputs without changing career records, approved selections, tailoring plans, or generated resumes.

Automated integrity checks do not establish factual accuracy or suitability for a particular application. Human review remains required.

## Implementation stages

| Stage | Scope | Status |
| --- | --- | --- |
| 5E-1 | Output integrity and artifact fingerprints | In progress |
| 5E-2 | Content quality and cross-format consistency | Planned |
| 5E-3 | Human review and approval tracking | Planned |
| 5E-4 | Integration and regression testing | Planned |
| 5E-5 | Documentation and release | Planned |

## 5E-1: Output integrity

The initial review service supports:

- Standard generation manifests (`manifest.yaml`).
- Tailored generation manifests (`tailoring-manifest.yaml`).
- Markdown, DOCX, and PDF output.
- Manifest job ID and format consistency.
- Safe, workspace-contained artifact paths.
- File existence and nonempty-file checks.
- Markdown UTF-8 decoding.
- DOCX ZIP package and document-structure validation.
- PDF signature, readability, encryption, and page-count validation.
- SHA-256 fingerprints and file-size recording.

The service writes a separate `review-report.yaml` file beside the generation manifest.

### Running a standard review

From the ResumeForge workspace:

```bash
python -m resumeforge.resume_review --root . review JOB-ID
```

### Running a tailored review

```bash
python -m resumeforge.resume_review --root . review JOB-ID --tailored
```

Replace `JOB-ID` with the actual job posting identifier.

DOCX and PDF review require the optional document dependencies:

```bash
python -m pip install -e ".[documents]"
```

### Review report

The report records:

- Review version and timestamp.
- Job ID and generation type.
- Source manifest path, size, and SHA-256.
- Each generated artifact's format and path.
- Artifact size and SHA-256.
- Readability and validation status.
- Automated review status.
- Human review status.

The initial human review status is always `pending`.

### Safety boundaries

The review service:

- Does not modify master career records.
- Does not modify approved selections or tailoring plans.
- Does not modify generated resume files.
- Does not rewrite or invent resume content.
- Does not automatically approve a resume for submission.
- Does not treat successful rendering as proof of factual accuracy.

The report fingerprints the files as observed during review. It does not claim to know whether those files have changed since their original generation.

## Next stages

### 5E-2: Content quality

Planned checks include missing expected content, duplicate content, excluded content appearing in output, unverified-source warnings, and consistency across output formats.

### 5E-3: Human review

Add an explicit review workflow with reviewer decisions, timestamps, reviewed artifact fingerprints, and stale-review detection.

### 5E-4: Integration

Exercise ordinary and tailored generation across all supported formats, including malformed files, missing dependencies, changed artifacts, and privacy safeguards.

### 5E-5: Release

Update the main documentation, validate the complete test suite, and verify CI across supported Python versions.

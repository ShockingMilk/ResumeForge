# Job Posting Import and Analysis

## Purpose

ResumeForge can import job postings and produce a structured,
reviewable list of job requirements.

This functionality is separate from the master career database.

Imported job postings must never modify career records.

## Supported formats

- Plain text (`.txt`)
- Markdown (`.md`)
- PDF (`.pdf`)
- Microsoft Word (`.docx`)

PDF and DOCX support requires the optional `documents` dependencies.

Pasted text is also supported.

## Importing a job posting

Run commands from the ResumeForge project directory.

### Import a text file

```bash
python -m resumeforge.job_postings import \
    --title "Systems Administrator" \
    --company "Example Organization" \
    --location "Remote" \
    --file "/path/to/job-posting.pdf"
```

The file extension determines the import format.

### Import pasted text

```bash
python -m resumeforge.job_postings import \
    --title "Systems Administrator" \
    --company "Example Organization" \
    --text "Paste the job posting text here."
```

For longer postings, standard input is more convenient:

```bash
python -m resumeforge.job_postings import \
    --title "Systems Administrator" \
    --company "Example Organization" \
    --stdin
```

Paste the job description and finish input with:

- macOS/Linux: `Ctrl+D`
- Windows: `Ctrl+Z`, then Enter

## Storage structure

Each posting receives a stable identifier.

```text
job-postings/
├── incoming/
│   └── systems-administrator-xxxxxxxx/
│       ├── source.pdf
│       ├── extracted.txt
│       └── posting.yaml
└── analyzed/
    └── systems-administrator-xxxxxxxx.yaml
```

The original source is preserved.

`extracted.txt` contains the text used by the analysis engine.

`posting.yaml` contains import metadata.

The analyzed YAML file contains the extracted requirements.

## Analyzing a posting

First, list imported postings:

```bash
python -m resumeforge.job_postings list
```

Analyze a specific posting:

```bash
python -m resumeforge.job_postings analyze JOB_ID
```

Replace `JOB_ID` with the identifier returned during import.

The analysis is saved under:

```text
job-postings/analyzed/
```

## Requirement classifications

Each extracted requirement receives one classification.

| Classification | Meaning |
| --- | --- |
| required | Explicitly mandatory based on wording or section |
| preferred | Explicitly desirable but not necessarily mandatory |
| inferred | Potential requirement identified from context |

Inferred requirements must receive particular attention during review.

The extraction engine uses deterministic text rules. It does not understand every employer's writing style, and it can miss requirements or misclassify statements.

## Requirement categories

The initial categories are:

- education
- certification
- experience
- technical_skill
- responsibility
- other

Categories are suggestions and can be corrected.

## Reviewing the analysis

Open the generated YAML file in a text editor.

Each requirement includes:

- `requirement_id`
- `text`
- `classification`
- `category`
- `source_section`
- `review_status`
- `user_notes`

The initial review status is `needs_review`.

Review the wording, classification, and category.

Add missing requirements and remove statements that are not actual qualifications.

Do not proceed to career matching until the analysis accurately represents the posting.

## Additional requirement metadata

Analysis version 2 adds two fields:

### Categories

The `categories` field contains every applicable category.

For example, a Windows Server experience requirement may contain:

```yaml
category: experience
categories:
  - experience
  - technical_skill
```

The original `category` field remains the primary category for compatibility.

### Skill tags

The `skill_tags` field identifies technologies and skills independently of the requirement category.

For example:

```yaml
skill_tags:
  - windows_server
  - system_administration
```

A networking and troubleshooting requirement might contain:

```yaml
skill_tags:
  - networking
  - troubleshooting
```

These tags will help Phase 4 identify relevant career evidence even when the wording in a job posting differs from the wording in a career record.

Tags are suggestions and should be reviewed before matching.

## Privacy

Job postings and application information may contain private information.

The repository's `.gitignore` rules protect the incoming and analyzed directories from accidental Git tracking.

Keep actual job postings and application records in a private ResumeForge repository.

Never put personal career records or actual job applications in the public template repository.

## Limitations

The initial implementation:

- Does not use AI.
- Does not fetch job postings from URLs.
- Does not perform career matching.
- Does not generate resumes.
- Does not establish that a candidate possesses any requirement.
- Does not guarantee that every requirement will be extracted.

These capabilities are addressed in later development phases.

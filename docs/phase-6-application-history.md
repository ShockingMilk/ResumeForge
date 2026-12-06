# Phase 6 — Application History and Reproducibility

## Purpose

Phase 6 adds private application tracking, historical preservation, and generation provenance to ResumeForge.

An application is a distinct record linked to an imported job posting. Multiple applications may reference the same posting.

The application record tracks its current status. A separate append-only event log records status changes and other milestones.

ResumeForge preserves application history at two related levels:

1. **Generation-time preservation:** each resume generation creates a bundle containing the exact input files used, selected record identifiers, and environment information.
2. **Application snapshots:** a snapshot archives the generation bundle, generated artifacts, and relevant application workflow files.

This separation ensures that later changes to the career database do not rewrite the historical inputs used to generate an earlier resume.

## Application storage

```text
applications/
└── APP-2026-0001/
    ├── application.yaml
    ├── events.jsonl
    └── snapshots/
        ├── SNAP-20261204T120000-a1b2c3d4/
        │   ├── manifest.yaml
        │   └── workspace/
        │       ├── job-postings/
        │       ├── data/
        │       ├── config/
        │       └── output/
        └── SNAP-20261205T150000-e5f6a7b8/
            ├── manifest.yaml
            └── workspace/
```

Application IDs are independent of job IDs. The application ID format is `APP-YYYY-NNNN`.

Snapshot IDs include a UTC timestamp and random suffix. Each capture creates a new snapshot directory. ResumeForge does not provide a command to overwrite or edit an existing snapshot.

Generation bundles are stored separately under the generated resume's output directory:

```text
output/
└── resumes/
    └── systems-admin-12345678/
        ├── manifest.yaml
        ├── resume.md
        └── generation-inputs/
            └── GEN-20261204T120000-a1b2c3d4/
                ├── manifest.yaml
                └── inputs/
                    ├── data/
                    ├── config/
                    └── job-postings/
```

The application snapshot archives the generation bundle so that it remains available as part of the application's historical record.

## Application statuses

The current status is stored in `application.yaml`.

| Status | Meaning |
| --- | --- |
| `draft` | Application record created; preparation has not necessarily begun |
| `preparing` | Application materials are being prepared |
| `submitted` | Application has been submitted |
| `interviewing` | Interview process is underway |
| `offer` | An offer has been received |
| `accepted` | Offer accepted |
| `rejected` | Application was rejected |
| `withdrawn` | Application withdrawn |
| `closed` | Application process closed for another reason |

Status changes are also recorded in `events.jsonl`.

## Event history

Events are stored as JSON Lines. Each line contains:

- Event ID.
- Sequence number.
- UTC timestamp.
- Event type.
- Event payload.
- Previous event hash.
- Current event hash.

The current event hash is calculated from the event contents, excluding the hash field itself. The next event references that hash.

This hash chain detects accidental changes, missing entries, reordered events, and edits that do not recalculate the chain. It is an integrity check, not a digital signature. Someone who deliberately rewrites the entire log and recalculates every hash could construct a new internally consistent chain.

The event log is never rewritten by normal ResumeForge event operations. A lock file prevents two concurrent ResumeForge processes from appending to the same event log simultaneously.

## Generation-time input preservation

Each resume generation creates a unique generation-input bundle.

The bundle preserves the exact bytes of the input files collected for that generation, rather than relying on the current contents of the career database when an application snapshot is eventually captured.

Depending on the generation workflow and files available, the bundle can include:

- The approved career-record selection.
- The personal profile.
- The selected career records.
- The selected resume profile.
- The job posting and related source files.
- Relevant analysis, matching, priority, tailoring, and review workflow files.

The generation manifest identifies the bundle and records its fingerprint. The bundle manifest records the preserved input paths, sizes, SHA-256 hashes, selected record IDs, and environment information.

Environment information includes the ResumeForge version, generation version, Python version, platform, and relevant installed dependencies. Rendering dependencies are recorded when applicable to the requested output formats.

The bundle is created during generation. It is not reconstructed later from the current career database.

## Snapshot contents

A capture preserves relevant application files when they exist, including:

- Original imported job posting files.
- Extracted posting text and posting metadata.
- Reviewed requirement analysis.
- Matching report.
- Requirement priority plan.
- Approved career-record selection.
- Personal profile and selected career records.
- Tailoring plan and review reports.
- Resume profile referenced by the generation manifest.
- Generation manifest and generation-input bundle.
- Generated resume files and other generated artifacts.

When a generation bundle is available, its selected-record list is used as the historical record of which career records were used at generation time. The snapshot does not substitute later versions of those records for the preserved generation-time copies.

For legacy applications without a generation bundle, snapshot capture uses the existing approved selection and current selected career records.

Only selected career records are copied from the career database. Restricted selected records cause capture to fail rather than being copied.

Unselected career records and evidence attachments are not copied. Evidence references already present in workflow records remain preserved, but the associated evidence files are outside this snapshot scope.

The original source file and extracted posting text are hashed independently. This matters because the imported posting metadata's `source_sha256` represents the extracted text, not necessarily the original PDF or DOCX bytes.

## Inspecting a snapshot

Use `inspect` to display the contents and metadata of a preserved snapshot:

```bash
resumeforge applications --root . inspect \
  APP-2026-0001 SNAP-20261204T120000-a1b2c3d4
```

Inspection displays information such as:

- Application and job identifiers.
- Snapshot identifier and capture timestamp.
- Snapshot file count and manifest fingerprint.
- Captured environment information.
- Selected career-record identifiers.
- Generation bundle information.
- Generated artifacts.
- Preserved file inventory.
- Snapshot note, when provided.

Inspection is read-only. It does not replace integrity verification.

## Integrity verification

Each snapshot manifest contains a SHA-256 digest and byte size for every preserved file.

The application event log also records the snapshot manifest's SHA-256 digest.

Verification checks:

1. Event sequence numbers.
2. Previous-event hash links.
3. Event hashes.
4. Snapshot manifest fingerprints.
5. Snapshot identity and application references.
6. Every preserved file's existence.
7. Every preserved file's SHA-256 digest and byte size.
8. Agreement between application snapshot metadata and event history.
9. Generation manifest and generation bundle relationships.
10. Generation bundle input paths, sizes, and fingerprints.

Verify an application and its snapshots:

```bash
resumeforge applications --root . verify APP-2026-0001
```

A successful verification means the preserved files match their recorded fingerprints and the checked manifest and event relationships are consistent.

It does not prove that the source information was factually correct when captured, nor does it prove who created or approved the files.

## Recovery and reproducibility boundaries

Snapshots preserve exact generated artifact files. These files can be recovered from the snapshot without regenerating the resume.

The generation-input bundle provides provenance: it identifies the files and environment information recorded at generation time. This helps explain how a particular artifact was produced and supports later review or attempted regeneration.

ResumeForge does not promise that regenerating a document on a different machine, Python version, dependency version, or operating system will produce byte-identical output. PDF and DOCX files can contain generated metadata, and rendering libraries may change output between versions.

The distinction is:

- **Artifact recovery:** retrieve the exact generated file preserved in the snapshot.
- **Input recovery:** retrieve the exact input files preserved in the generation bundle.
- **Regeneration:** run the generator again using preserved inputs. The resulting document may differ at the byte level.

The captured environment information improves traceability but is not a complete virtual environment or dependency lockfile. Full environment reconstruction and deterministic regeneration are separate capabilities.

## Commands

Create an application from an imported job posting:

```bash
resumeforge applications --root . create systems-admin-12345678
```

List applications:

```bash
resumeforge applications --root . list
```

Show one application:

```bash
resumeforge applications --root . show APP-2026-0001
```

Update its status:

```bash
resumeforge applications --root . status APP-2026-0001 preparing

resumeforge applications --root . status APP-2026-0001 submitted
```

Record an interview:

```bash
resumeforge applications --root . event APP-2026-0001 \
  --type interview \
  --date 2026-12-10 \
  --note "First-round interview completed."
```

Record a follow-up:

```bash
resumeforge applications --root . event APP-2026-0001 \
  --type follow_up \
  --date 2026-12-12 \
  --note "Sent a thank-you message."
```

Capture the current application materials:

```bash
resumeforge applications --root . capture APP-2026-0001
```

Inspect a preserved snapshot:

```bash
resumeforge applications --root . inspect \
  APP-2026-0001 SNAP-20261204T120000-a1b2c3d4
```

Verify event history and snapshots:

```bash
resumeforge applications --root . verify APP-2026-0001
```

The `--root` option may be omitted when the current working directory is the ResumeForge workspace.

## Privacy

Application records, generation bundles, and snapshots may contain personal career information, job postings, contact details, interview notes, and generated resumes.

The entire `applications/` directory is excluded from Git tracking by default. Personal career data and generated outputs must remain outside public repositories.

Generation bundles under `output/resumes/` also contain copies of personal input files. Protect them in the same way as the original career database and application snapshots.

Snapshots and generation bundles are local copies, not encrypted archives. Filesystem permissions and backup encryption remain the user's responsibility.

Maintain protected backups of application history and generated artifacts. A snapshot stored on the same device is not a substitute for a separate backup.

# Phase 6 — Application History and Reproducibility

## Purpose

Phase 6 adds private application tracking and historical preservation to ResumeForge.

An application is a distinct record linked to an imported job posting. Multiple applications may reference the same posting.

The application record tracks its current status. A separate append-only event log records status changes and other milestones. Snapshots preserve the exact workflow files and generated artifacts that existed when the snapshot was created.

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

This hash chain detects accidental changes, missing entries, reordered events, and edits that do not recalculate the chain. It is an integrity check, not a digital signature: someone who deliberately rewrites the entire log and recalculates every hash could construct a new internally consistent chain.

The event log is never rewritten by normal ResumeForge event operations. A lock file prevents two concurrent ResumeForge processes from appending to the same event log simultaneously.

## Snapshot contents

A capture preserves the following files when they exist:

- Original imported job posting files.
- Extracted posting text and posting metadata.
- Reviewed requirement analysis.
- Matching report.
- Requirement priority plan.
- Approved career-record selection.
- Approved selected career records.
- Personal profile used by generation.
- Tailoring plan.
- Resume profile referenced by a generation manifest.
- Generation and tailoring manifests.
- Generated resume files.
- Resume review reports.

Only selected career records are copied from the career database. Restricted selected records cause capture to fail rather than being copied.

Unselected career records and evidence attachments are not copied. Evidence references already present in workflow records remain preserved, but the associated evidence files are outside this snapshot scope.

The original source file and extracted posting text are hashed independently. This matters because the imported posting metadata's `source_sha256` represents the extracted text, not necessarily the original PDF or DOCX bytes.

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
8. Agreement between application snapshot metadata and the event history.

A successful verification means the preserved files match their recorded fingerprints. It does not prove that the source information was factually correct when captured.

## Reproducibility boundaries

ResumeForge preserves the exact inputs and output artifacts used for an application.

This allows the user to inspect what was used and recover the exact generated documents that were preserved.

It does not promise that regenerating a document on a different machine, Python version, dependency version, or operating system will produce byte-identical output. PDF and DOCX files can contain generated metadata, and rendering libraries may change output between versions.

The snapshot records the ResumeForge version and Python version as useful environment context. Full environment locking and deterministic regeneration can be developed separately.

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

Verify event history and snapshots:

```bash
resumeforge applications --root . verify APP-2026-0001
```

The `--root` option may be omitted when the current working directory is the ResumeForge workspace.

## Privacy

Application records and snapshots may contain personal career information, job postings, contact details, interview notes, and generated resumes.

The entire `applications/` directory is excluded from Git tracking by default. Keep personal ResumeForge workspaces private and maintain protected backups.

Snapshots are local copies, not encrypted archives. Filesystem permissions and backup encryption remain the user's responsibility.

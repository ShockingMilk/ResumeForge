# Getting Started

## Requirements

- Python 3.11 or later
- Git
- A local ResumeForge workspace

No AI provider or cloud service is required.

## Installation

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it.

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

```cmd
.venv\Scripts\activate.bat
```

Linux and macOS:

```bash
source .venv/bin/activate
```

Install ResumeForge:

```bash
python -m pip install -e ".[dev]"
```

## Initialize the workspace

```bash
resumeforge init
```

Initialization creates the local directory structure and an initial personal profile.

Existing files are not overwritten.

## Check the environment and workspace

```bash
resumeforge doctor
```

The diagnostic command performs read-only checks of:

- The active Python runtime version.
- Required runtime dependencies.
- Expected workspace directories.
- The presence of the initial personal profile.
- Required JSON Schema files and their validity.
- Access permissions for directories used by workspace operations.

The Python runtime version is informational. ResumeForge requires Python 3.11 or later.

Diagnostics do not inspect or display personal career records. Filesystem permission results are advisory and cannot guarantee that future write operations will succeed.

## Validate the workspace

```bash
resumeforge validate
```

The validator checks the profile, career records, and references between records.

`doctor` and `validate` serve different purposes:

- `doctor` checks the local environment and workspace setup.
- `validate` checks the integrity of career data and its relationships.

Run both when troubleshooting a workspace.

## Add career information

Use the interactive commands:

```bash
resumeforge add employment
resumeforge add achievement
resumeforge add education
resumeforge add certification
resumeforge add skill
resumeforge add project
resumeforge add volunteer
resumeforge add evidence
```

ResumeForge assigns a stable identifier to each new record.

## Browse your records

List all records:

```bash
resumeforge list
```

Filter by category:

```bash
resumeforge list employment
```

View one record:

```bash
resumeforge show EMP-001
```

## Local data locations

| Information | Location |
| --- | --- |
| Personal profile | `data/personal/` |
| Employment | `data/career/employment/` |
| Achievements | `data/career/achievements/` |
| Education | `data/career/education/` |
| Certifications | `data/career/certifications/` |
| Skills | `data/career/skills/` |
| Projects | `data/career/projects/` |
| Volunteer experience | `data/career/volunteer/` |
| Evidence | `data/evidence/` |

## Privacy

The personal career repository should be private.

Career information, evidence, job postings, applications, and generated resumes are excluded from Git tracking by default.

Review `.gitignore` and Git's tracked-file list before entering personal information.

```bash
git ls-files data/
```

If personal information has already been committed, `.gitignore` does not remove it from history.

See [Privacy and Security](privacy-and-security.md).

## More information

- [Career Database Guide](career-database.md)
- [Data Model](data-model.md)
- [Architecture](architecture.md)
- [Development Guide](development.md)
- [Privacy and Security](privacy-and-security.md)

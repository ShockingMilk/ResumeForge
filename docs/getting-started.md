# Getting Started

## 1. Requirements

- Python 3.11 or later
- Git
- A local copy of the ResumeForge repository

No internet connection is required after the project dependencies have been installed.

## 2. Create a virtual environment

From the project directory:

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

## 3. Install ResumeForge

For normal use:

```bash
python -m pip install -e .
```

For development and testing:

```bash
python -m pip install -e ".[dev]"
```

## 4. Initialize your workspace

Run:

```bash
resumeforge init
```

This creates the local data directories and an initial profile.

Existing files are not overwritten.

## 5. Validate the workspace

Run:

```bash
resumeforge validate
```

A successful validation means the supported YAML records meet their JSON Schema requirements.

## 6. Entering personal information

Your profile is located at:

```text
data/personal/profile.yaml
```

Employment records will be stored in:

```text
data/career/employment/
```

Achievement records will be stored in:

```text
data/career/achievements/
```

Evidence will be stored locally in:

```text
data/evidence/
```

These locations are excluded from Git tracking by default.

## 7. Important privacy step

Before entering real personal information:

1. Create a private repository for your personal ResumeForge workspace.
2. Confirm the repository visibility is Private.
3. Review `.gitignore`.
4. Confirm personal directories are not tracked.
5. Keep original evidence documents in the local evidence directory.

Do not assume that making a repository private removes information already exposed in a public Git history.

## 8. Current command reference

```bash
resumeforge --help
resumeforge --version
resumeforge init
resumeforge validate
```

Additional commands will be introduced as the project develops.

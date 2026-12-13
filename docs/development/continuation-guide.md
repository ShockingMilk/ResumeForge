# ResumeForge — Continuation Guide

## 1. Purpose

This document allows development of ResumeForge to continue across separate
ChatGPT conversations without losing project direction, architectural
decisions, or implementation history.

The repository is the durable source of truth.

A new conversation must establish the actual state of the repository before
proposing or implementing changes.

## 2. Required Initial Reading

Before making changes, review:

1. `README.md`
2. `docs/development/project-status.md`
3. `docs/architecture/decisions/README.md`
4. `ShockingMilk/project-foundation`

Read relevant architecture documentation and decision records before
changing affected components.

If the foundation repository is not already available locally, consult:

https://github.com/ShockingMilk/project-foundation

Do not assume the foundation's contents from memory. Verify its current
guidance.

## 3. Repository Verification

Begin by establishing the current repository state.

Run:

```bash
git status --short
git branch --show-current
git log -5 --oneline
```

Inspect the application structure:

```bash
find src/resumeforge -maxdepth 4 -type f | sort
find tests -maxdepth 4 -type f | sort
find docs -maxdepth 4 -type f | sort
```

Inspect project configuration:

```bash
cat pyproject.toml
```

Do not use `rg` as a required command. Use `grep`, `find`, and `sed` where
necessary.

Preserve all uncommitted changes.

Never assume the repository is identical to the last conversation.

## 4. Development Rules

### Before implementation

- Identify the exact milestone being continued.
- Inspect the actual relevant source files.
- Inspect the associated tests.
- Identify shared services and callers.
- Identify any existing validation or approval rules.
- Determine whether a similar capability already exists.
- Avoid duplicate implementations.
- Identify all files that must change together.

### During implementation

- Follow project-foundation principles.
- Keep responsibilities separated.
- Prefer shared service logic over route-specific business logic.
- Preserve CLI compatibility.
- Preserve existing data formats unless a migration is justified.
- Maintain backward compatibility where practical.
- Keep validation strict.
- Never silently approve consequential user decisions.
- Never weaken existing security safeguards to make tests pass.

### Delivering changes

The user prefers complete file contents in the conversation for local
application and testing.

Provide cohesive batches rather than unnecessarily splitting related
changes into many small milestones.

For every batch, include:

1. Purpose.
2. Files changed.
3. Complete replacement contents where practical.
4. Local testing commands.
5. Expected results.
6. Any migration or compatibility considerations.

Do not modify the repository remotely.

Do not commit, push, or release without explicit approval.

## 5. Testing

The latest reported baseline is:

`374 passed, 1 warning`

This is not a substitute for testing the current repository.

After changes, run the narrow affected test suite first:

```bash
.venv/bin/python -m pytest -q tests/path/to/affected_tests.py
```

Then run the full suite:

```bash
.venv/bin/python -m pytest -q
```

When appropriate, also run:

```bash
.venv/bin/python -m compileall -q src
git diff --check
```

If the project has configured formatting or linting commands, inspect
`pyproject.toml` and use the established commands.

Never report tests as passing unless the user or an available execution
environment has actually run them.

Investigate warnings rather than silently dismissing them.

## 6. ResumeForge Architecture Rules

ResumeForge uses a hybrid architecture:

- FastAPI/Jinja local web interface.
- Existing CLI.
- Shared Python application services.
- User-controlled local workspace.

Business logic and validation belong in shared services, not duplicated
inside web routes or templates.

The web interface should present workflow state and invoke services.

The CLI should continue to use the same underlying workflow rules.

The workspace must remain separate from the repository.

## 7. Workflow Integrity

The application contains consequential approval workflows.

Preserve these principles:

- Imported job data is not automatically trusted.
- Job analysis must be reviewed and approved.
- Match reports require explicit review.
- Stale source data must be detected.
- Resume selections require explicit approval.
- Requirement priorities require explicit review.
- Tailoring wording and factual anchors must be validated.
- Resume generation must use approved inputs.
- Application records and history must preserve integrity.

Never bypass a review or approval step merely to simplify an implementation.

In particular, do not weaken exact requirement-text validation in
`resume_tailoring.py` or related services.

Priority-plan refresh behavior must preserve:

- Existing priorities and notes for retained requirements.
- Historical records for removed requirements.
- Explicit acknowledgment of archived requirements.
- Fresh review of current requirements after refresh.
- Source fingerprint checks.

## 8. Current Project Direction

The immediate project focus is Phase 7A.

Continue the interactive career workbench rather than jumping prematurely
into AI features.

The next conversation should inspect the current implementation and
determine the next incomplete Phase 7A task.

Areas to verify include:

- Resume Studio end-to-end workflow.
- Application Tracker integration.
- Application history and snapshot integrity.
- GUI usability and consistency.
- CSRF and request security.
- Request limits and URL validation.
- Integration and acceptance testing.

Do not assume a listed item is unfinished without inspecting the repository.

## 9. Context-Window Handoff Procedure

When a conversation approaches its context limit:

1. Stop introducing unrelated work.
2. Identify the exact current milestone.
3. Record completed changes.
4. Record all changed files.
5. Record test results and warnings.
6. Record any remaining failures or uncertainties.
7. Update `project-status.md`.
8. Update relevant architecture decision records.
9. Provide a ready-to-copy introduction for the next conversation.

The next conversation must begin by reading the repository documentation
and inspecting the actual working tree.

Do not repeat completed work unless verification reveals a problem.

## 10. Completion Criteria

A milestone is complete only when:

- Implementation is complete.
- Relevant tests pass.
- Full test suite has been run when appropriate.
- Documentation is updated.
- The project-status document reflects the new state.
- The user has reviewed and approved any requested Git operations.

The project is not considered pushed or released merely because local tests
pass.

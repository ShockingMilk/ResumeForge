# ResumeForge — Project Status

Last updated: 2026-12-11

## 1. Project Identity

- Project: ResumeForge
- Repository: https://github.com/ShockingMilk/ResumeForge
- Organization: ShockingMilk
- Current branch: `feature/gui-dashboard`
- Foundation: `ShockingMilk/project-foundation`
- Project type: Local-first resume management and job application workflow
- Primary implementation language: Python
- Primary interfaces: Local web application and CLI
- Workspace model: User-controlled local workspace

ResumeForge is a structured resume and career-management application. It
supports maintaining career information, analyzing job postings, matching
requirements, selecting relevant experience, tailoring resumes, and managing
job applications.

## 2. Development Principles

All development must follow `ShockingMilk/project-foundation`.

Key requirements:

- Local-first operation.
- No mandatory subscriptions or recurring service costs.
- User-controlled workspace and data.
- Modular, responsibility-based architecture.
- Shared application services between the web interface and CLI.
- Configuration-driven behavior.
- Explicit approval for consequential workflow operations.
- Strong validation of user-provided and imported data.
- Separation of application logic, presentation, models, and storage.
- Tests should mirror the application structure.
- Documentation, scripts, and generated artifacts should remain organized.
- No personal or private information in source control or Git history.
- Preserve existing functionality when adding new features.

## 3. Architecture

ResumeForge uses a hybrid application architecture.

### Web interface

- Local FastAPI application.
- Jinja templates.
- Browser-based career and resume workflow.
- Local workspace access.
- User-controlled workflow approval.

### CLI

- Existing command-line interface.
- Supports administrative and automated workflows.
- Shares application services with the web interface.

### Application services

The service layer contains the primary workflow logic.

The web application and CLI must not independently implement competing
versions of the same business rules.

### Data and workspace

- Structured resume and career information.
- Imported and analyzed job postings.
- Match reports.
- Resume selections.
- Requirement priority plans.
- Tailoring plans.
- Generated resume documents.
- Application tracking records and history.

The workspace is user-controlled and separate from the source repository.

## 4. Roadmap

### Phases 1–6: Core Application

Status: Complete.

The original application foundation and core resume-management functionality
have been implemented.

### Phase 7: Interactive Experience and Optional AI

The accepted direction is a hybrid local application with AI introduced
only after the core experience is reliable.

#### Phase 7A — Interactive Career Workbench

Status: In progress.

Sub-milestones:

- 7A.1 — Shared application services.
- 7A.2 — Local web application foundation.
- 7A.3 — Core interactive workflows.
- 7A.4 — Usability, validation, and workflow safeguards.
- 7A.5 — Integration and acceptance testing.

The GUI dashboard, Career Library, and Job Workspace are part of this phase.

Completed or implemented functionality includes:

- Career Library and career-record management.
- Skill verification workflow.
- Job posting import and analysis.
- Job analysis review and approval.
- Requirement matching.
- Match-report review and stale-source handling.
- Resume selection and explicit approval.
- Requirement prioritization and review.
- Resume Studio tailoring workflow.
- Resume generation in supported document formats.
- Resume review and generation feedback.
- Local web application and shared services.

#### Recent completion: Priority Plan Refresh

Status: Implemented, tested, and pushed to GitHub.

The priority-plan refresh workflow addresses changes to approved job sources.

Implemented safeguards:

- Approved-source validation before creating or refreshing priority plans.
- Source fingerprints to detect stale priority plans.
- Preservation of existing priorities and notes for retained requirements.
- Permanent archiving of removed requirements.
- Explicit acknowledgment of archived requirements.
- Fresh review required for current requirements after refresh.
- Stale plans cannot be marked reviewed or used for tailoring.
- Existing strict requirement-text validation remains intact.

Latest verification:

`374 passed, 1 warning`

The user confirmed the changes were pushed to GitHub after the tests passed.

### Phase 7B — AI-Assisted Tools

Status: Not started.

AI assistance is optional and must not replace user approval or established
validation rules.

### Phase 7C — Local AI

Status: Not started.

Investigate local AI capabilities after the core interactive experience is
stable.

Local-first operation remains the preferred direction.

### Phase 7D — Planning

Status: Not started.

Develop additional planning and career-management functionality.

### Phase 7E — Integration and Acceptance

Status: Not started.

Perform full integration and acceptance testing across the application.

## 5. Outstanding Work

The following areas require continued work or verification.

### Phase 7A completion

- Continue improving Resume Studio.
- Verify end-to-end resume tailoring and generation workflows.
- Continue Application Tracker integration.
- Verify application history and snapshot integrity.
- Review the full GUI experience for consistency and usability.
- Complete integration and acceptance testing.

### Security and reliability

Previously identified security work includes:

- CSRF protection.
- Request-size and request-rate limits where appropriate.
- Host validation.
- Secure session handling.
- URL validation.
- Upload restrictions and validation.
- Workspace privacy and access boundaries.
- Concurrency and file-integrity safeguards.

Inspect the current implementation before assuming any of these remain
unfinished.

### Known follow-up items

- Investigate the remaining test warning (previously associated with
  Starlette/httpx TestClient deprecation).
- Verify the career skill-verification workflow and its routes.
- Revisit the deferred DuckDuckGo toast fallback if still relevant.

## 6. Latest Verified Baseline

As of 2026-12-11:

- Branch: `feature/gui-dashboard`
- Priority-plan refresh: pushed to GitHub.
- Full test suite: 374 passed.
- Warnings: 1.
- No known test failures from the latest reported run.

The test result is historical evidence. Always run the current test suite
before making claims about the current working tree.

## 7. Development Workflow

The user prefers:

1. Inspect actual repository files before proposing changes.
2. Review relevant project-foundation guidance.
3. Identify all files affected by a milestone.
4. Provide complete file contents for changes whenever practical.
5. Group related changes into cohesive implementation batches.
6. Include exact local commands for testing.
7. Wait for test results before proceeding.
8. Preserve existing work and uncommitted changes.
9. Do not commit, push, or release without explicit user approval.

The user performs local development and testing.

Do not assume ChatGPT Work, Codex, or remote development access is being used.

## 8. Source of Truth

Use this order of authority:

1. Current repository source code and tests.
2. `ShockingMilk/project-foundation`.
3. This project-status document.
4. Architecture decision records.
5. Continuation guide.
6. Prior conversation history.

If a document conflicts with the actual implementation, investigate and
reconcile the discrepancy instead of blindly following either source.

Update this document whenever a milestone is completed, a significant
architectural decision is approved, or the verified test baseline changes.

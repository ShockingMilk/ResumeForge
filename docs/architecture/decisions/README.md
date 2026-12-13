# ResumeForge — Architecture Decisions

This directory records significant architectural decisions affecting
ResumeForge.

The purpose is to preserve decisions across development sessions and
prevent future changes from unintentionally reversing approved direction.

## Accepted Architectural Decisions

### 1. Hybrid Application Architecture

Status: Accepted

ResumeForge uses a hybrid local application:

- FastAPI and Jinja for the browser interface.
- The existing CLI remains supported.
- Both interfaces share Python application services.
- Business logic must not be independently duplicated in routes and CLI
  commands.

### 2. Local-First Operation

Status: Accepted

ResumeForge should operate locally and use a user-controlled workspace.

Mandatory external services and recurring subscription costs are not
requirements of the core application.

### 3. AI Is Deferred

Status: Accepted

AI functionality is not a prerequisite for the core career-management
workflow.

The interactive workbench must be reliable before AI-assisted functionality
is introduced.

### 4. Explicit Approval

Status: Accepted

The application must distinguish between:

- Imported information.
- Draft information.
- Reviewed information.
- Approved information.
- Generated output.

Consequential actions must not silently promote unreviewed information
into approved state.

### 5. Strict Requirement Validation

Status: Accepted

Resume tailoring must validate against the actual approved job requirements.

Exact requirement-text validation must not be weakened to accommodate stale
or outdated priority plans.

### 6. Priority Plan Refresh and History

Status: Accepted

Refreshing a priority plan must not discard useful user decisions.

- Retained requirements preserve their priorities and notes.
- Removed requirements remain archived.
- Archived requirements require explicit acknowledgment.
- Current requirements require fresh review after refresh.
- Source fingerprints determine whether the plan matches approved sources.

### 7. Shared Services

Status: Accepted

The web application and CLI must use shared service-layer functionality.

Routes and templates are presentation and orchestration layers, not
independent business-logic implementations.

## Decision Record Maintenance

Create a dedicated numbered decision record when a significant new
architectural decision is approved.

Suggested filename:

`ADR-0001-short-description.md`

Each decision record should contain:

- Title.
- Status.
- Date.
- Context.
- Decision.
- Consequences.
- Alternatives considered, where relevant.

Do not invent historical decisions or claim that an unapproved proposal
has been accepted.

Update this index whenever a new decision record is added.

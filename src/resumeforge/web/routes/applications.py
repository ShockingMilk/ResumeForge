"""Application Tracker routes.

These routes provide a browser interface to the shared application-history
services. Business rules and persistence remain in the service layer.
"""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from resumeforge.application_models import (
    APPLICATION_STATUSES,
    ApplicationHistoryError,
)
from resumeforge.services.applications import (
    add_tracked_application_event,
    capture_application_snapshot,
    create_tracked_application,
    get_tracked_application,
    inspect_application_snapshot,
    list_tracked_application_events,
    list_tracked_applications,
    update_tracked_application_status,
    verify_tracked_application,
)
from resumeforge.services.jobs import list_job_postings

router = APIRouter(prefix="/applications", tags=["applications"])

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))

APPLICATION_ERRORS = (
    ApplicationHistoryError,
    ValueError,
    FileNotFoundError,
    OSError,
)

MAX_NOTE_LENGTH = 4000


def _render_tracker(
    request: Request,
    *,
    error: str | None = None,
    success: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Render the application list and available imported jobs."""
    root = request.app.state.workspace_root

    try:
        applications = list_tracked_applications(root)
        postings = list_job_postings(root)
        load_error = None
    except (ValueError, OSError) as exc:
        applications = []
        postings = []
        load_error = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="applications.html",
        context={
            "request": request,
            "applications": applications,
            "postings": postings,
            "statuses": sorted(APPLICATION_STATUSES),
            "error": error or load_error,
            "success": success,
        },
        status_code=status_code,
    )


def _render_application_detail(
    request: Request,
    application_id: str,
    *,
    error: str | None = None,
    success: str | None = None,
    snapshot: dict[str, Any] | None = None,
    verification: dict[str, Any] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Load and render one application and its event history."""
    root = request.app.state.workspace_root

    try:
        application = get_tracked_application(root, application_id)
        event_report = list_tracked_application_events(root, application_id)
    except APPLICATION_ERRORS as exc:
        return HTMLResponse(str(exc), status_code=404)

    return templates.TemplateResponse(
        request=request,
        name="application_detail.html",
        context={
            "request": request,
            "application": application,
            "events": event_report["events"],
            "event_issues": event_report["issues"],
            "statuses": sorted(APPLICATION_STATUSES),
            "error": error,
            "success": success,
            "snapshot": snapshot,
            "verification": verification,
        },
        status_code=status_code,
    )


@router.get("/", response_class=HTMLResponse)
async def application_tracker(request: Request) -> HTMLResponse:
    """Display tracked applications and imported jobs available to track."""
    return _render_tracker(request)


@router.post("/create")
async def create_application_submission(request: Request) -> Response:
    """Create an application linked to an imported job posting."""
    form = await request.form()
    job_id = str(form.get("job_id", "")).strip()

    if not job_id:
        return _render_tracker(
            request,
            error="Select an imported job posting before creating an application.",
            status_code=400,
        )

    root = request.app.state.workspace_root

    try:
        existing = list_tracked_applications(root)

        # Avoid accidentally creating duplicate tracker entries for the
        # same imported posting through repeated form submissions.
        matching = next(
            (item for item in existing if item.get("job_id") == job_id),
            None,
        )

        if matching is not None:
            return RedirectResponse(
                url=f"/applications/{matching['application_id']}",
                status_code=303,
            )

        result = create_tracked_application(root, job_id)
    except APPLICATION_ERRORS as exc:
        return _render_tracker(
            request,
            error=str(exc),
            status_code=400,
        )

    return RedirectResponse(
        url=f"/applications/{result['application_id']}",
        status_code=303,
    )


@router.get("/{application_id}", response_class=HTMLResponse)
async def application_detail(
    request: Request,
    application_id: str,
) -> Response:
    """Display one application's current state and history."""
    return _render_application_detail(
        request,
        application_id,
    )


@router.post("/{application_id}/status")
async def update_application_status_submission(
    request: Request,
    application_id: str,
) -> Response:
    """Update application status and append the corresponding event."""
    form = await request.form()

    status = str(form.get("status", "")).strip()
    note = str(form.get("note", "")).strip()

    if len(note) > MAX_NOTE_LENGTH:
        return _render_application_detail(
            request,
            application_id,
            error=f"Status notes cannot exceed {MAX_NOTE_LENGTH} characters.",
            status_code=400,
        )

    try:
        update_tracked_application_status(
            request.app.state.workspace_root,
            application_id,
            status,
            note=note,
        )
    except APPLICATION_ERRORS as exc:
        return _render_application_detail(
            request,
            application_id,
            error=str(exc),
            status_code=400,
        )

    return RedirectResponse(
        url=f"/applications/{application_id}",
        status_code=303,
    )


@router.post("/{application_id}/events")
async def add_application_event_submission(
    request: Request,
    application_id: str,
) -> Response:
    """Append a user-defined event or note to application history."""
    form = await request.form()

    event_type = str(form.get("event_type", "note")).strip().lower()
    occurred_on = str(form.get("occurred_on", "")).strip() or None
    note = str(form.get("note", "")).strip()

    if len(note) > MAX_NOTE_LENGTH:
        return _render_application_detail(
            request,
            application_id,
            error=f"Event notes cannot exceed {MAX_NOTE_LENGTH} characters.",
            status_code=400,
        )

    try:
        add_tracked_application_event(
            request.app.state.workspace_root,
            application_id,
            event_type=event_type,
            occurred_on=occurred_on,
            note=note,
        )
    except APPLICATION_ERRORS as exc:
        return _render_application_detail(
            request,
            application_id,
            error=str(exc),
            status_code=400,
        )

    return RedirectResponse(
        url=f"/applications/{application_id}",
        status_code=303,
    )


@router.post("/{application_id}/snapshots")
async def capture_application_snapshot_submission(
    request: Request,
    application_id: str,
) -> Response:
    """Capture an immutable snapshot of the application's current inputs."""
    form = await request.form()
    note = str(form.get("note", "")).strip()

    if len(note) > MAX_NOTE_LENGTH:
        return _render_application_detail(
            request,
            application_id,
            error=f"Snapshot notes cannot exceed {MAX_NOTE_LENGTH} characters.",
            status_code=400,
        )

    try:
        result = capture_application_snapshot(
            request.app.state.workspace_root,
            application_id,
            note=note,
        )
    except APPLICATION_ERRORS as exc:
        return _render_application_detail(
            request,
            application_id,
            error=str(exc),
            status_code=400,
        )

    return RedirectResponse(
        url=(f"/applications/{application_id}/snapshots/{result['snapshot']['snapshot_id']}"),
        status_code=303,
    )


@router.get("/{application_id}/snapshots/{snapshot_id}")
async def application_snapshot_detail(
    request: Request,
    application_id: str,
    snapshot_id: str,
) -> Response:
    """Inspect one historical snapshot without modifying it."""
    try:
        snapshot = inspect_application_snapshot(
            request.app.state.workspace_root,
            application_id,
            snapshot_id,
        )
    except APPLICATION_ERRORS as exc:
        return _render_application_detail(
            request,
            application_id,
            error=str(exc),
            status_code=404,
        )

    return _render_application_detail(
        request,
        application_id,
        snapshot=snapshot,
    )


@router.post("/{application_id}/verify")
async def verify_application_submission(
    request: Request,
    application_id: str,
) -> Response:
    """Verify event history, snapshot manifests, and archived files."""
    try:
        verification = verify_tracked_application(
            request.app.state.workspace_root,
            application_id,
        )
    except APPLICATION_ERRORS as exc:
        return _render_application_detail(
            request,
            application_id,
            error=str(exc),
            status_code=400,
        )

    return _render_application_detail(
        request,
        application_id,
        verification=verification,
    )

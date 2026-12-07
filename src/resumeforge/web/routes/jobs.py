"""Job Workspace routes."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from resumeforge.job_postings import JobPostingError
from resumeforge.matching import MatchingError
from resumeforge.services.jobs import (
    analyze_job_posting,
    get_job_analysis,
    get_job_posting,
    import_job_posting,
    list_job_postings,
)
from resumeforge.services.matching import (
    get_job_match_report,
    match_job_posting,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


def _render_import(
    request: Request,
    *,
    errors: list[str] | None = None,
    values: dict[str, str] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="job_import.html",
        context={
            "request": request,
            "errors": errors or [],
            "values": values or {},
        },
        status_code=status_code,
    )


def _analysis_is_ready_for_matching(
    analysis: dict[str, Any] | None,
) -> bool:
    """Check whether the analysis appears to have passed its review gate.

    The matching engine repeats these checks and remains authoritative.
    This helper only controls whether the web interface offers the action.
    """
    if not isinstance(analysis, dict):
        return False

    if analysis.get("analysis_status") != "reviewed":
        return False

    requirements = analysis.get("requirements")
    if not isinstance(requirements, list):
        return False

    valid_classifications = {"required", "preferred", "inferred"}

    for requirement in requirements:
        if not isinstance(requirement, dict):
            return False

        if requirement.get("review_status") != "reviewed":
            return False

        if requirement.get("classification_conflict") is True:
            return False

        if requirement.get("classification") not in valid_classifications:
            return False

    return True


def _load_match_report(
    root: Path,
    job_id: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Load a match report, distinguishing absence from a damaged report."""
    try:
        return get_job_match_report(root, job_id), None
    except MatchingError as exc:
        report_path = root / "job-postings" / "matches" / f"{job_id}.yaml"

        if not report_path.is_file():
            return None, None

        return None, str(exc)
    except (ValueError, OSError) as exc:
        return None, str(exc)


@router.get("/", response_class=HTMLResponse)
async def job_workspace(request: Request) -> HTMLResponse:
    """List imported job postings."""
    try:
        postings = list_job_postings(request.app.state.workspace_root)
        error = None
    except ValueError as exc:
        postings = []
        error = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="jobs.html",
        context={
            "request": request,
            "postings": postings,
            "error": error,
        },
    )


@router.get("/import", response_class=HTMLResponse)
async def import_job_form(request: Request) -> HTMLResponse:
    """Display the pasted-text job import form."""
    return _render_import(request)


@router.post("/import", response_class=HTMLResponse)
async def import_job_submission(
    request: Request,
) -> Response:
    """Import a job posting from pasted text."""
    form = await request.form()

    values = {
        "title": str(form.get("title", "")).strip(),
        "company": str(form.get("company", "")).strip(),
        "location": str(form.get("location", "")).strip(),
        "url": str(form.get("url", "")).strip(),
        "pasted_text": str(form.get("pasted_text", "")),
    }

    errors: list[str] = []

    if not values["title"]:
        errors.append("Job title is required.")

    if not values["pasted_text"].strip():
        errors.append("Paste the job description before importing.")

    if errors:
        return _render_import(
            request,
            errors=errors,
            values=values,
            status_code=400,
        )

    try:
        posting = import_job_posting(
            request.app.state.workspace_root,
            title=values["title"],
            company=values["company"],
            location=values["location"],
            url=values["url"],
            pasted_text=values["pasted_text"],
        )
    except (JobPostingError, ValueError, OSError) as exc:
        return _render_import(
            request,
            errors=[str(exc)],
            values=values,
            status_code=400,
        )

    return RedirectResponse(
        url=f"/jobs/{posting['job_id']}",
        status_code=303,
    )


@router.get("/{job_id}", response_class=HTMLResponse)
async def job_posting_detail(
    request: Request,
    job_id: str,
) -> HTMLResponse:
    """Display posting metadata, analysis, and any match report."""
    root = request.app.state.workspace_root

    try:
        posting = get_job_posting(root, job_id)
    except ValueError as exc:
        return HTMLResponse(str(exc), status_code=400)

    if posting is None:
        return HTMLResponse("Job posting not found.", status_code=404)

    analysis: dict[str, Any] | None = None
    analysis_error = None

    try:
        analysis = get_job_analysis(root, job_id)
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as exc:
        analysis_error = str(exc)

    match_report: dict[str, Any] | None = None
    match_error = None

    if analysis is not None:
        match_report, match_error = _load_match_report(root, job_id)

    return templates.TemplateResponse(
        request=request,
        name="job_detail.html",
        context={
            "request": request,
            "posting": posting,
            "analysis": analysis,
            "analysis_error": analysis_error,
            "can_match": _analysis_is_ready_for_matching(analysis),
            "match_report": match_report,
            "match_error": match_error,
        },
    )


@router.post("/{job_id}/analyze")
async def analyze_job_submission(
    request: Request,
    job_id: str,
) -> Response:
    """Generate a deterministic draft analysis."""
    try:
        analyze_job_posting(
            request.app.state.workspace_root,
            job_id,
        )
    except (JobPostingError, ValueError, FileNotFoundError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    return RedirectResponse(
        url=f"/jobs/{job_id}",
        status_code=303,
    )


@router.post("/{job_id}/match")
async def match_job_submission(
    request: Request,
    job_id: str,
) -> Response:
    """Generate a match report, requiring explicit permission to replace one."""
    form = await request.form()

    overwrite_value = str(form.get("overwrite", "")).strip().lower()
    overwrite = overwrite_value in {"1", "true", "yes", "on"}

    try:
        match_job_posting(
            request.app.state.workspace_root,
            job_id,
            overwrite=overwrite,
        )
    except (MatchingError, ValueError, FileNotFoundError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    return RedirectResponse(
        url=f"/jobs/{job_id}",
        status_code=303,
    )

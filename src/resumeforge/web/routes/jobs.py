"""Job Workspace routes."""

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from resumeforge.job_postings import JobPostingError
from resumeforge.matching import MatchingError
from resumeforge.resume_errors import ResumeGenerationError
from resumeforge.resume_io import write_yaml
from resumeforge.services.jobs import (
    VALID_CATEGORIES,
    VALID_CLASSIFICATIONS,
    analyze_job_posting,
    approve_job_analysis,
    get_job_analysis,
    get_job_posting,
    import_job_posting,
    list_job_postings,
    update_job_requirement,
)
from resumeforge.services.matching import (
    get_job_match_report,
    match_job_posting,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))

MAX_POSTING_URL_LENGTH = 2048


def _is_safe_http_url(value: str) -> bool:
    """Return whether a supplied URL is a valid absolute HTTP(S) URL."""
    if not value or len(value) > MAX_POSTING_URL_LENGTH:
        return False

    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return False

    if any(character.isspace() for character in value):
        return False

    try:
        parsed = urlsplit(value)

        if parsed.scheme.lower() not in {"http", "https"}:
            return False

        if not parsed.netloc or not parsed.hostname:
            return False

        if parsed.username is not None or parsed.password is not None:
            return False

        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False

        return True
    except ValueError:
        return False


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
    if not isinstance(requirements, list) or not requirements:
        return False

    for requirement in requirements:
        if not isinstance(requirement, dict):
            return False

        if requirement.get("review_status") != "reviewed":
            return False

        if requirement.get("classification_conflict") is True:
            return False

        if requirement.get("classification") not in VALID_CLASSIFICATIONS:
            return False

        if requirement.get("category") not in VALID_CATEGORIES:
            return False

    return True


def _match_report_is_stale(
    analysis: dict[str, Any] | None,
    report: dict[str, Any] | None,
) -> bool:
    """Compare the report's matching inputs with the current analysis."""
    if not isinstance(analysis, dict) or not isinstance(report, dict):
        return False

    if analysis.get("analysis_status") != "reviewed":
        return True

    if report.get("source_analysis_version") != analysis.get("analysis_version"):
        return True

    analysis_requirements = analysis.get("requirements")
    report_requirements = report.get("requirements")

    if not isinstance(analysis_requirements, list):
        return True

    if not isinstance(report_requirements, list):
        return True

    if len(analysis_requirements) != len(report_requirements):
        return True

    report_by_id = {
        item.get("requirement_id"): item for item in report_requirements if isinstance(item, dict)
    }

    if len(report_by_id) != len(report_requirements):
        return True

    compared_fields = (
        "text",
        "classification",
        "category",
        "categories",
        "skill_tags",
    )

    for requirement in analysis_requirements:
        if not isinstance(requirement, dict):
            return True

        report_item = report_by_id.get(requirement.get("requirement_id"))

        if report_item is None:
            return True

        for field in compared_fields:
            report_field = "requirement_text" if field == "text" else field
            current_value = requirement.get(
                field,
                []
                if field
                in {
                    "categories",
                    "skill_tags",
                }
                else None,
            )
            report_value = report_item.get(
                report_field,
                []
                if field
                in {
                    "categories",
                    "skill_tags",
                }
                else None,
            )

            if current_value != report_value:
                return True

    return False


def _match_report_fingerprint(report: dict[str, Any]) -> str:
    """Hash report content without its acknowledgment metadata."""
    content = {
        key: value
        for key, value in report.items()
        if key not in {"review_status", "reviewed_report_sha256"}
    }
    serialized = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _match_report_has_current_review(report: dict[str, Any]) -> bool:
    """Return whether review acknowledgment is bound to the displayed report."""
    return report.get("review_status") == "reviewed" and report.get(
        "reviewed_report_sha256"
    ) == _match_report_fingerprint(report)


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

    if values["url"] and not _is_safe_http_url(values["url"]):
        errors.append(
            "Posting URL must be a valid absolute HTTP or HTTPS URL without embedded credentials."
        )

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

    match_report_stale = _match_report_is_stale(analysis, match_report)

    requirements = analysis.get("requirements", []) if isinstance(analysis, dict) else []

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
            "match_report_stale": match_report_stale,
            "match_report_needs_review": bool(
                match_report
                and (match_report_stale or not _match_report_has_current_review(match_report))
            ),
            "match_report_reviewed": bool(
                match_report
                and not match_report_stale
                and _match_report_has_current_review(match_report)
            ),
            "requirements": requirements,
            "valid_classifications": sorted(VALID_CLASSIFICATIONS),
            "valid_categories": sorted(VALID_CATEGORIES),
            "reviewed_count": sum(
                isinstance(item, dict) and item.get("review_status") == "reviewed"
                for item in requirements
            ),
            "requirement_count": len(requirements),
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


@router.post("/{job_id}/requirements/{requirement_id}/update")
async def update_job_requirement_submission(
    request: Request,
    job_id: str,
    requirement_id: str,
) -> Response:
    """Save edits and the user's review decision for one requirement."""
    form = await request.form()

    categories = [
        item.strip() for item in str(form.get("categories", "")).split(",") if item.strip()
    ]
    skill_tags = [
        item.strip() for item in str(form.get("skill_tags", "")).split(",") if item.strip()
    ]

    try:
        update_job_requirement(
            request.app.state.workspace_root,
            job_id,
            requirement_id,
            text=str(form.get("text", "")),
            classification=str(form.get("classification", "")),
            category=str(form.get("category", "")),
            categories=categories,
            skill_tags=skill_tags,
            user_notes=str(form.get("user_notes", "")),
            resolve_conflict=str(form.get("resolve_conflict", "")).lower()
            in {"1", "true", "yes", "on"},
            mark_reviewed=str(form.get("mark_reviewed", "")).lower() in {"1", "true", "yes", "on"},
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    return RedirectResponse(
        url=f"/jobs/{job_id}#requirement-{requirement_id}",
        status_code=303,
    )


@router.post("/{job_id}/approve")
async def approve_job_submission(
    request: Request,
    job_id: str,
) -> Response:
    """Approve the analysis after every requirement passes validation."""
    try:
        approve_job_analysis(
            request.app.state.workspace_root,
            job_id,
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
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


@router.post("/{job_id}/match/review")
async def review_match_report_submission(
    request: Request,
    job_id: str,
) -> Response:
    """Persist acknowledgment of the current, non-stale match report."""
    root = request.app.state.workspace_root

    try:
        analysis = get_job_analysis(root, job_id)
        report = get_job_match_report(root, job_id)
    except (MatchingError, ValueError, FileNotFoundError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    if not _analysis_is_ready_for_matching(analysis):
        return HTMLResponse(
            "Approve the current requirement analysis before reviewing its match report.",
            status_code=409,
        )

    if _match_report_is_stale(analysis, report):
        return HTMLResponse(
            "This match report is stale. Approve the current analysis and "
            "regenerate the report before reviewing it.",
            status_code=409,
        )

    report["review_status"] = "reviewed"
    report["reviewed_report_sha256"] = _match_report_fingerprint(report)
    report_path = root / "job-postings" / "matches" / f"{job_id}.yaml"

    try:
        write_yaml(report_path, report, overwrite=True)
    except (ResumeGenerationError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    return RedirectResponse(
        url=f"/jobs/{job_id}#match-report",
        status_code=303,
    )

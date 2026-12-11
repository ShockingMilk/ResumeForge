"""Resume Studio routes.

The routes collect explicit user decisions and delegate all workflow
validation and persistence to the shared ResumeForge services.
"""

from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from resumeforge.document_renderers import SUPPORTED_FORMATS
from resumeforge.job_postings import JobPostingError
from resumeforge.matching import MatchingError
from resumeforge.requirement_prioritization import RequirementPrioritizationError
from resumeforge.resume_errors import ResumeGenerationError
from resumeforge.resume_profiles import ResumeProfileError
from resumeforge.resume_review import ResumeReviewError
from resumeforge.resume_tailoring import ResumeTailoringError
from resumeforge.services.jobs import get_job_posting, list_job_postings
from resumeforge.services.matching import get_job_match_report
from resumeforge.services.resumes import (
    create_resume_priority_draft,
    create_resume_selection,
    create_resume_tailoring_draft,
    generate_standard_resume,
    generate_tailored_resume,
    get_resume_priority_plan,
    get_resume_selection,
    get_resume_tailoring_plan,
    list_resume_profiles_for_workspace,
    record_resume_human_review,
    refresh_resume_priority_plan,
    review_generated_resume,
    update_resume_priority_plan,
    update_resume_selection,
    update_resume_tailoring_plan,
    validate_resume_tailoring_plan,
)

router = APIRouter(prefix="/resumes", tags=["resumes"])
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))

WORKFLOW_ERRORS = (
    JobPostingError,
    MatchingError,
    RequirementPrioritizationError,
    ResumeGenerationError,
    ResumeProfileError,
    ResumeReviewError,
    ResumeTailoringError,
    ValueError,
    OSError,
    yaml.YAMLError,
)

SELECTION_DIRECTORY = Path("job-postings") / "selections"
PRIORITY_DIRECTORY = Path("job-postings") / "priorities"
TAILORING_DIRECTORY = Path("job-postings") / "tailoring"
OUTPUT_DIRECTORY = Path("output") / "resumes"


def _checked(form: Any, name: str) -> bool:
    """Interpret a conventional HTML checkbox value."""
    return str(form.get(name, "")).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _read_yaml_mapping(path: Path) -> dict[str, Any] | None:
    """Read an optional YAML mapping without treating absence as an error."""
    if not path.is_file():
        return None

    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    return document if isinstance(document, dict) else None


def _load_studio_context(
    request: Request,
    job_id: str,
    *,
    error: str | None = None,
) -> dict[str, Any]:
    """Load the available workflow state for one job."""
    root: Path = request.app.state.workspace_root
    posting = get_job_posting(root, job_id)

    if posting is None:
        raise ValueError("Job posting not found.")

    match_report = None
    match_error = None

    try:
        match_report = get_job_match_report(root, job_id)
    except (MatchingError, ValueError, OSError) as exc:
        match_error = str(exc)

    selection_path = root / SELECTION_DIRECTORY / f"{job_id}.yaml"
    priority_path = root / PRIORITY_DIRECTORY / f"{job_id}.yaml"
    tailoring_path = root / TAILORING_DIRECTORY / f"{job_id}.yaml"

    priority_source_current = None
    priority_source_error = None
    archived_requirements = []
    unacknowledged_archive_count = 0

    selection = None
    priority_plan = None
    tailoring_plan = None

    if selection_path.is_file():
        selection = get_resume_selection(root, job_id)["selection"]

    if priority_path.is_file():
        priority_result = get_resume_priority_plan(root, job_id)
        priority_plan = priority_result["plan"]
        priority_source_current = priority_result["source_current"]
        priority_source_error = priority_result["source_error"]
        archived_requirements = priority_plan.get(
            "archived_requirements",
            [],
        )
        unacknowledged_archive_count = priority_result["unacknowledged_archive_count"]

    if tailoring_path.is_file():
        tailoring_plan = get_resume_tailoring_plan(root, job_id)["plan"]

    profiles = list_resume_profiles_for_workspace(root)

    output_directory = root / OUTPUT_DIRECTORY / job_id
    standard_manifest = output_directory / "manifest.yaml"
    tailored_manifest = output_directory / "tailoring-manifest.yaml"
    review_report = _read_yaml_mapping(output_directory / "review-report.yaml")

    standard_outputs = _read_yaml_mapping(standard_manifest)
    tailored_outputs = _read_yaml_mapping(tailored_manifest)

    priority_groups = []

    if priority_plan:
        for classification in ("required", "preferred", "inferred"):
            items = [
                item
                for item in priority_plan.get("requirements", [])
                if item.get("classification") == classification
            ]

            if items:
                reviewed_count = sum(
                    item.get("priority_review_status") == "reviewed" for item in items
                )

                priority_groups.append(
                    {
                        "classification": classification,
                        "items": items,
                        "count": len(items),
                        "reviewed_count": reviewed_count,
                    }
                )

    priority_total = len(priority_plan.get("requirements", [])) if priority_plan else 0

    priority_reviewed = (
        sum(
            item.get("priority_review_status") == "reviewed"
            for item in priority_plan.get("requirements", [])
        )
        if priority_plan
        else 0
    )

    saved_messages = {
        "priorities-saved": (
            "Priority changes saved. If you changed any values, the plan needs review again."
        ),
        "priorities-reviewed": ("Priority plan saved and marked reviewed."),
    }
    success = saved_messages.get(request.query_params.get("saved"))

    return {
        "request": request,
        "posting": posting,
        "job_id": job_id,
        "match_report": match_report,
        "match_error": match_error,
        "selection": selection,
        "priority_plan": priority_plan,
        "tailoring_plan": tailoring_plan,
        "profiles": profiles,
        "default_profile": "general",
        "supported_formats": SUPPORTED_FORMATS,
        "standard_manifest": standard_outputs,
        "tailored_manifest": tailored_outputs,
        "review_report": review_report,
        "error": error,
        "priority_groups": priority_groups,
        "priority_total": priority_total,
        "priority_reviewed": priority_reviewed,
        "success": success,
        "priorities-refreshed": (
            "Priority plan refreshed. Existing priorities and notes were "
            "preserved where possible; current requirements need fresh review."
        ),
        "priority_source_current": priority_source_current,
        "priority_source_error": priority_source_error,
        "archived_requirements": archived_requirements,
        "unacknowledged_archive_count": unacknowledged_archive_count,
    }


def _render_studio(
    request: Request,
    job_id: str,
    *,
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Render the complete job-specific Resume Studio."""
    try:
        context = _load_studio_context(request, job_id, error=error)
    except WORKFLOW_ERRORS as exc:
        return HTMLResponse(str(exc), status_code=400)

    return templates.TemplateResponse(
        request=request,
        name="resume_studio.html",
        context=context,
        status_code=status_code,
    )


def _redirect(
    job_id: str,
    *,
    saved: str | None = None,
) -> RedirectResponse:
    """Redirect to the job's Resume Studio page with optional feedback."""
    url = f"/resumes/{job_id}"

    if saved:
        url = f"{url}?saved={saved}"

    return RedirectResponse(
        url=url,
        status_code=303,
    )


@router.get("/", response_class=HTMLResponse)
async def resume_studio_index(request: Request) -> HTMLResponse:
    """List jobs and their resume-workflow entry points."""
    try:
        postings = list_job_postings(request.app.state.workspace_root)
        error = None
    except WORKFLOW_ERRORS as exc:
        postings = []
        error = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="resumes.html",
        context={
            "request": request,
            "postings": postings,
            "error": error,
        },
    )


@router.get("/{job_id}", response_class=HTMLResponse)
async def resume_studio_detail(
    request: Request,
    job_id: str,
) -> HTMLResponse:
    """Display selection, prioritization, tailoring, and generation."""
    return _render_studio(request, job_id)


@router.post("/{job_id}/selection/create")
async def selection_create(
    request: Request,
    job_id: str,
) -> Response:
    """Create a selection draft from the existing match report."""
    try:
        create_resume_selection(
            request.app.state.workspace_root,
            job_id,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/selection/update")
async def selection_update(
    request: Request,
    job_id: str,
) -> Response:
    """Save explicit career-record decisions and optional approval."""
    form = await request.form()

    try:
        current = get_resume_selection(
            request.app.state.workspace_root,
            job_id,
        )["selection"]

        decisions: dict[str, str] = {}
        notes: dict[str, str] = {}

        for item in current["records"]:
            record_id = item["record_id"]
            decisions[record_id] = str(
                form.get(f"decision_{record_id}", item.get("decision", "pending"))
            )
            notes[record_id] = str(form.get(f"notes_{record_id}", item.get("user_notes", "")))

        update_resume_selection(
            request.app.state.workspace_root,
            job_id,
            decisions=decisions,
            notes=notes,
            match_report_reviewed=_checked(form, "match_report_reviewed"),
            approve=_checked(form, "approve_selection"),
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/priorities/create")
async def priority_create(
    request: Request,
    job_id: str,
) -> Response:
    """Create a requirement-priority draft."""
    try:
        create_resume_priority_draft(
            request.app.state.workspace_root,
            job_id,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/priorities/refresh")
async def priority_refresh(
    request: Request,
    job_id: str,
) -> Response:
    """Refresh priorities while preserving decisions and archiving removals."""
    try:
        refresh_resume_priority_plan(
            request.app.state.workspace_root,
            job_id,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id, saved="priorities-refreshed")


@router.post("/{job_id}/priorities/update")
async def priority_update(
    request: Request,
    job_id: str,
) -> Response:
    """Save requirement priorities and optionally complete their review."""
    form = await request.form()

    try:
        current = get_resume_priority_plan(
            request.app.state.workspace_root,
            job_id,
        )["plan"]

        priorities: dict[str, str] = {}
        notes: dict[str, str] = {}

        acknowledge_archived = [
            item["requirement_id"]
            for item in current.get("archived_requirements", [])
            if _checked(form, f"acknowledge_archived_{item['requirement_id']}")
        ]

        for item in current["requirements"]:
            requirement_id = item["requirement_id"]
            priorities[requirement_id] = str(
                form.get(
                    f"priority_{requirement_id}",
                    item.get("priority", "medium"),
                )
            )
            notes[requirement_id] = str(
                form.get(
                    f"priority_notes_{requirement_id}",
                    item.get("priority_notes", ""),
                )
            )

        update_resume_priority_plan(
            request.app.state.workspace_root,
            job_id,
            priorities=priorities,
            notes=notes,
            acknowledge_archived=acknowledge_archived,
            mark_reviewed=_checked(form, "mark_priorities_reviewed"),
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(
        job_id,
        saved=(
            "priorities-reviewed"
            if _checked(form, "mark_priorities_reviewed")
            else "priorities-saved"
        ),
    )


@router.post("/{job_id}/tailoring/create")
async def tailoring_create(
    request: Request,
    job_id: str,
) -> Response:
    """Create a tailoring draft from approved source material."""
    try:
        create_resume_tailoring_draft(
            request.app.state.workspace_root,
            job_id,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/tailoring/update")
async def tailoring_update(
    request: Request,
    job_id: str,
) -> Response:
    """Save item decisions, wording choices, and optional approval."""
    form = await request.form()

    try:
        current = get_resume_tailoring_plan(
            request.app.state.workspace_root,
            job_id,
        )["plan"]

        decisions: dict[str, dict[str, Any]] = {}

        for item in current["items"]:
            item_id = item["item_id"]
            decisions[item_id] = {
                "decision": str(
                    form.get(
                        f"decision_{item_id}",
                        item.get("decision", "pending"),
                    )
                ),
                "wording_decision": str(
                    form.get(
                        f"wording_{item_id}",
                        item.get("wording_decision", "original"),
                    )
                ),
                "approved_text": (str(form.get(f"approved_text_{item_id}", "")).strip() or None),
                "user_notes": str(
                    form.get(
                        f"notes_{item_id}",
                        item.get("user_notes", ""),
                    )
                ),
            }

        update_resume_tailoring_plan(
            request.app.state.workspace_root,
            job_id,
            decisions=decisions,
            mark_reviewed=_checked(form, "mark_tailoring_reviewed"),
            approve=_checked(form, "approve_tailoring"),
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


def _generation_options(form: Any) -> tuple[str, list[str], bool]:
    """Validate profile, requested formats, and explicit overwrite intent."""
    profile_id = str(form.get("profile_id", "general")).strip()
    formats = [
        output_format
        for output_format in form.getlist("formats")
        if output_format in SUPPORTED_FORMATS
    ]

    if not formats:
        formats = ["markdown"]

    return profile_id, formats, _checked(form, "overwrite")


@router.post("/{job_id}/generate/standard")
async def generate_standard(
    request: Request,
    job_id: str,
) -> Response:
    """Generate a standard resume from an approved selection."""
    form = await request.form()

    try:
        profile_id, formats, overwrite = _generation_options(form)
        generate_standard_resume(
            request.app.state.workspace_root,
            job_id,
            profile_id=profile_id,
            output_formats=formats,
            overwrite=overwrite,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/generate/tailored")
async def generate_tailored(
    request: Request,
    job_id: str,
) -> Response:
    """Generate a tailored resume from an approved tailoring plan."""
    form = await request.form()

    try:
        profile_id, formats, overwrite = _generation_options(form)
        generate_tailored_resume(
            request.app.state.workspace_root,
            job_id,
            profile_id=profile_id,
            output_formats=formats,
            overwrite=overwrite,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/validate-tailoring")
async def validate_tailoring(
    request: Request,
    job_id: str,
) -> Response:
    """Run the authoritative tailoring-plan validator."""
    try:
        validate_resume_tailoring_plan(
            request.app.state.workspace_root,
            job_id,
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/review/{generation_type}")
async def review_generation(
    request: Request,
    job_id: str,
    generation_type: str,
) -> Response:
    """Run automated integrity and quality checks."""
    if generation_type not in {"standard", "tailored"}:
        return HTMLResponse("Unknown generation type.", status_code=404)

    try:
        review_generated_resume(
            request.app.state.workspace_root,
            job_id,
            tailored=generation_type == "tailored",
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)


@router.post("/{job_id}/human-review/{generation_type}")
async def human_review(
    request: Request,
    job_id: str,
    generation_type: str,
) -> Response:
    """Record a human decision against the unchanged reviewed artifacts."""
    if generation_type not in {"standard", "tailored"}:
        return HTMLResponse("Unknown generation type.", status_code=404)

    form = await request.form()

    try:
        record_resume_human_review(
            request.app.state.workspace_root,
            job_id,
            reviewer=str(form.get("reviewer", "")),
            decision=str(form.get("decision", "")),
            notes=str(form.get("notes", "")),
            tailored=generation_type == "tailored",
        )
    except WORKFLOW_ERRORS as exc:
        return _render_studio(request, job_id, error=str(exc), status_code=400)

    return _redirect(job_id)

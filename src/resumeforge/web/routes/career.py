"""Career Library routes."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from resumeforge.records import RECORD_TYPES, _parse_value
from resumeforge.services.career import (
    create_career_record,
    get_career_record,
    list_career_records,
    set_skill_verification,
)

router = APIRouter(prefix="/career", tags=["career"])
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


def _record_fields(record_type: str) -> list[dict[str, Any]]:
    """Return template-friendly field definitions."""
    definition = RECORD_TYPES[record_type]
    fields = []

    for field in definition["fields"]:
        item = {
            "key": field[0],
            "label": field[1],
            "kind": field[2],
            "required": field[3],
            "default": field[4],
            "choices": field[5] if len(field) > 5 else (),
        }
        fields.append(item)

    return fields


def _render_new_record(
    request: Request,
    record_type: str,
    *,
    errors: list[str] | None = None,
    values: dict[str, Any] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Render the new-record form."""
    definition = RECORD_TYPES[record_type]
    return templates.TemplateResponse(
        request=request,
        name="career_new.html",
        context={
            "request": request,
            "record_type": record_type,
            "record_description": definition["description"],
            "fields": _record_fields(record_type),
            "errors": errors or [],
            "values": values or {},
        },
        status_code=status_code,
    )


@router.get("/", response_class=HTMLResponse)
async def career_library(request: Request) -> HTMLResponse:
    """Display career records."""
    root = request.app.state.workspace_root
    try:
        records = list_career_records(root)
        error = None
    except ValueError as exc:
        records = []
        error = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="create.html",
        context={
            "request": request,
            "records": records,
            "record_types": RECORD_TYPES,
            "error": error,
        },
    )


@router.get("/new/{record_type}", response_class=HTMLResponse)
async def new_career_record(
    request: Request,
    record_type: str,
) -> HTMLResponse:
    """Display a form for a supported career record type."""
    if record_type not in RECORD_TYPES:
        return HTMLResponse("Unknown career record type.", status_code=404)

    return _render_new_record(request, record_type)


@router.post("/new/{record_type}", response_class=HTMLResponse)
async def create_new_career_record(
    request: Request,
    record_type: str,
) -> Response:
    """Validate and save a career record."""
    if record_type not in RECORD_TYPES:
        return HTMLResponse("Unknown career record type.", status_code=404)

    form = await request.form()
    values: dict[str, Any] = {}
    errors: list[str] = []

    for field in RECORD_TYPES[record_type]["fields"]:
        key, label, kind, required, default = field[:5]
        choices = field[5] if len(field) > 5 else None

        raw_value = form.get(key, "")

        # Unchecked HTML checkboxes are omitted from form submissions.
        if kind == "bool":
            raw_value = "true" if raw_value else "false"
        else:
            raw_value = str(raw_value).strip()

        if not raw_value and default is not None:
            if kind == "list":
                raw_value = ",".join(str(item) for item in default)
            else:
                raw_value = str(default)

        if required and not raw_value:
            errors.append(f"{label} is required.")
            continue

        try:
            values[key] = _parse_value(kind, raw_value, choices)
        except ValueError as exc:
            errors.append(f"{label}: {exc}")

    if errors:
        return _render_new_record(
            request,
            record_type,
            errors=errors,
            values={key: str(value) for key, value in form.items()},
            status_code=400,
        )

    try:
        result = create_career_record(
            request.app.state.workspace_root,
            record_type,
            values,
        )
    except (ValueError, OSError) as exc:
        return _render_new_record(
            request,
            record_type,
            errors=[str(exc)],
            values={key: str(value) for key, value in form.items()},
            status_code=400,
        )

    record_id = result["record"]["record_id"]
    return RedirectResponse(
        url=f"/career/{record_id}",
        status_code=303,
    )


@router.get("/{record_id}", response_class=HTMLResponse)
async def career_record_detail(
    request: Request,
    record_id: str,
) -> HTMLResponse:
    """Display one career record."""
    try:
        result = get_career_record(
            request.app.state.workspace_root,
            record_id,
        )
    except ValueError as exc:
        return HTMLResponse(str(exc), status_code=400)

    if result is None:
        return HTMLResponse("Career record not found.", status_code=404)

    return templates.TemplateResponse(
        request=request,
        name="career_record.html",
        context={
            "request": request,
            "result": result,
            "record": result["record"],
        },
    )


@router.post("/{record_id}/verification", name="update_skill_verification")
async def update_skill_verification(request: Request, record_id: str) -> Response:
    """Persist the user's explicit skill verification decision."""
    form = await request.form()
    decision = str(form.get("verified", ""))

    if decision not in {"true", "false"}:
        return HTMLResponse("Choose whether the skill is verified.", status_code=400)

    try:
        set_skill_verification(
            request.app.state.workspace_root,
            record_id,
            verified=decision == "true",
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
        return HTMLResponse(str(exc), status_code=400)

    return RedirectResponse(url=f"/career/{record_id}", status_code=303)

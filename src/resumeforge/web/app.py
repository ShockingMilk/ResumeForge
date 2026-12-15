"""FastAPI application for the local ResumeForge web interface."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from resumeforge.paths import resolve_project_root
from resumeforge.services.workspace import get_workspace_status
from resumeforge.web.routes import applications, career, jobs, resumes
from resumeforge.web.security import (
    DEFAULT_MAX_BODY_BYTES,
    RequestSecurityMiddleware,
)

WEB_DIRECTORY = Path(__file__).resolve().parent
TEMPLATE_DIRECTORY = WEB_DIRECTORY / "templates"
STATIC_DIRECTORY = WEB_DIRECTORY / "static"

LOCAL_HOST = "127.0.0.1"


def create_app(root: str | Path | None = None) -> FastAPI:
    """Create the web application for a specific local workspace."""
    project_root = resolve_project_root(root)

    app = FastAPI(
        title="ResumeForge",
        description="Local career portfolio and resume management.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.add_middleware(
        RequestSecurityMiddleware,
        max_body_bytes=DEFAULT_MAX_BODY_BYTES,
    )

    templates = Jinja2Templates(directory=str(TEMPLATE_DIRECTORY))
    app.state.workspace_root = project_root

    app.mount(
        "/static",
        StaticFiles(directory=str(STATIC_DIRECTORY)),
        name="static",
    )

    app.include_router(career.router)
    app.include_router(jobs.router)
    app.include_router(resumes.router)
    app.include_router(applications.router)

    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request) -> HTMLResponse:
        status = get_workspace_status(project_root)
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                "request": request,
                "workspace": {
                    **status,
                    "root": str(status["root"]),
                },
            },
        )

    @app.get("/health")
    async def health() -> dict[str, object]:
        status = get_workspace_status(project_root)
        return {
            "status": "ok",
            "workspace_initialized": status["initialized"],
            "profile_exists": status["profile_exists"],
            "schemas_complete": status["schemas_complete"],
            "missing_schemas": status["missing_schemas"],
        }

    return app


def run_server(root: str | Path, *, port: int = 8765) -> None:
    """Run the local-only ResumeForge web server."""
    import uvicorn

    app = create_app(root)
    print("Starting the local ResumeForge web interface.")
    print(f"Workspace: {resolve_project_root(root)}")
    print(f"Address: http://127.0.0.1:{port}")
    print("Press CTRL+C to stop the server.")

    uvicorn.run(
        app,
        host=LOCAL_HOST,
        port=port,
        log_level="info",
        access_log=False,
    )

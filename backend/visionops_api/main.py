"""Builds the API: shared services, error handling and routes."""
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .agent import AgentWorker
from .agent_routes import router as agent_router
from .analytics_routes import router as analytics_router
from .automation import Automation
from .dataset_routes import router as dataset_router
from .document_worker import DocumentWorker
from .errors import Problem
from .inspection_routes import router as inspection_router
from .knowledge_routes import router as knowledge_router
from .routes import router
from .system_routes import router as system_router
from .user_routes import router as user_router
from .video_routes import router as video_router
from .video_worker import VideoWorker
from .workflow_routes import router as workflow_router

log = logging.getLogger("visionops")


def _reply(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    error = {"code": code, "message": message, "request_id": request_id}
    return JSONResponse({"error": error}, status_code=status, headers={"X-Request-ID": request_id or ""})


def create_app(db, verifier, research=None, files=None, inspector=None, videos=None, embedder=None,
               llm=None) -> FastAPI:
    app = FastAPI(title="VisionOps AI", docs_url="/api/v1/docs", redoc_url=None,
                  openapi_url="/api/v1/openapi.json")
    app.state.db, app.state.verifier = db, verifier
    app.state.research, app.state.files = research, files
    app.state.inspector = inspector  # (photo, weights path, picture for the heatmap) -> result
    app.state.videos, app.state.worker = videos, VideoWorker(db, files, inspector)
    app.state.embedder, app.state.llm = embedder, llm
    app.state.documents = DocumentWorker(db, embedder)
    app.state.agent = AgentWorker(db, embedder, llm)
    app.state.automation = Automation(db, app.state.agent)
    app.state.worker.on_incident = app.state.automation.incident_created

    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex[:12]
        try:
            response = await call_next(request)
        except Exception:
            log.exception("Unexpected error, request %s", request.state.request_id)
            return _reply(request, 500, "unexpected", "Something went wrong on the server.")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(Problem)
    async def on_problem(request: Request, problem: Problem):
        return _reply(request, problem.status, problem.code, problem.message)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request: Request, error: RequestValidationError):
        first = error.errors()[0]
        field = next((str(part) for part in reversed(first["loc"]) if part not in ("body", "path")), "")
        message = first["msg"].removeprefix("Value error, ")
        return _reply(request, 422, "invalid", f"{field}: {message}" if field else message)

    @app.exception_handler(HTTPException)
    async def on_http_error(request: Request, error: HTTPException):
        return _reply(request, error.status_code, "http_error", str(error.detail))

    app.include_router(router, prefix="/api/v1")
    app.include_router(video_router, prefix="/api/v1")  # before inspections, whose paths are more general
    app.include_router(inspection_router, prefix="/api/v1")
    app.include_router(dataset_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")
    app.include_router(agent_router, prefix="/api/v1")
    app.include_router(workflow_router, prefix="/api/v1")
    app.include_router(user_router, prefix="/api/v1")
    app.include_router(analytics_router, prefix="/api/v1")
    app.include_router(system_router, prefix="/api/v1")
    return app

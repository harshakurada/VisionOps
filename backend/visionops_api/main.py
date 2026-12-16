"""Builds the API: settings, error handling and routes."""
import logging
import os
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .auth import TokenVerifier
from .dataset_routes import router as dataset_router
from .db import Database
from .errors import Problem
from .inspection_routes import router as inspection_router
from .routes import router

log = logging.getLogger("visionops")


def setting(name: str) -> str:
    """Read a setting, ignoring spaces or line breaks picked up while pasting."""
    return os.environ[name].strip()


def _reply(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    error = {"code": code, "message": message, "request_id": request_id}
    return JSONResponse({"error": error}, status_code=status, headers={"X-Request-ID": request_id or ""})


def create_app(db=None, verifier=None, datasets=None, dataset_files=None, model_files=None, files=None,
               inspector=None) -> FastAPI:
    app = FastAPI(title="VisionOps AI", docs_url="/api/v1/docs", redoc_url=None,
                  openapi_url="/api/v1/openapi.json")
    app.state.db = db or Database(setting("SUPABASE_URL").rstrip("/") + "/rest/v1", setting("SUPABASE_SECRET_KEY"))
    app.state.verifier = verifier or TokenVerifier(setting("SUPABASE_URL"))

    app.state.datasets, app.state.dataset_files = datasets, dataset_files
    app.state.model_files, app.state.files = model_files, files
    app.state.inspector = inspector  # (photo, weights path) -> result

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
    app.include_router(inspection_router, prefix="/api/v1")
    app.include_router(dataset_router, prefix="/api/v1")
    return app

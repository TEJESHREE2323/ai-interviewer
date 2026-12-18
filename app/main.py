"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import auth, interviews, reports, resumes
from app.config import get_settings
from app.database.connection import init_db, upload_directory
from app.services.errors import AppError

logger = logging.getLogger("ai_interviewer")

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    upload_directory()
    yield


app = FastAPI(
    title="Thought Frameworks Interviewer",
    description="Resume-aware mock interviews with Groq.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", []) if part not in {"body", "query", "path"})
    message = first.get("msg", "The request is not valid.")
    if field:
        message = f"{field}: {message}"
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "INVALID_REQUEST", "message": message}},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "The server had an unexpected problem. Please retry.",
            }
        },
    )


@app.get("/health", tags=["system"])
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "llm_configured": bool(settings.groq_api_key),
        "model": settings.groq_model,
        "video_available": settings.video_configured,
        "email_configured": settings.email_configured,
        "hr_email_configured": bool(settings.hr_report_emails),
    }


app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(interviews.router, prefix=API_PREFIX)
app.include_router(resumes.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)

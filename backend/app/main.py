import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from . import credit
from .config import get_settings
from .db import engine
from .messaging import Scheduler
from .notice import read_notice
from .routers import admin, auth, drishti, photos, encounters, heard_medicines, interview, labs, limits, listening, patients, voices
from .version import VERSION

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("gpai")


@asynccontextmanager
async def lifespan(_: FastAPI):
    scheduler = Scheduler()
    scheduler.start()
    yield
    scheduler.stop()


cfg = get_settings()
app = FastAPI(title="GP-AI API", version=VERSION, lifespan=lifespan, docs_url=None if cfg.is_production else "/docs",
              redoc_url=None, openapi_url=None if cfg.is_production else "/openapi.json")


@app.middleware("http")
async def protect(request: Request, call_next):
    # Browsers cannot add this header from another site without permission, which blocks forged requests.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-gpai") != "1":
        return JSONResponse({"detail": "Request blocked."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if off := credit.unavailable():
        response.headers["X-AI-Credit"] = off
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    # Name the field but never echo the submitted value, which may be clinical.
    first = exc.errors()[0]
    where = [str(p) for p in first["loc"] if p not in ("body", "query")]
    message = first["msg"].removeprefix("Value error, ")
    if first["type"] == "string_pattern_mismatch":
        message = "Check the format."
    prefix = f"{where[-1].replace('_', ' ').capitalize()}: " if where and first["type"] != "value_error" else ""
    return JSONResponse({"detail": prefix + message, "field": where[-1] if where else None}, 422)


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    log.error("%s %s failed: %s", request.method, request.scope.get("route") and request.scope["route"].path, type(exc).__name__)
    if isinstance(exc, (OSError, OperationalError)):  # for example a full or removed disk, or a database that cannot be written
        return JSONResponse({"detail": "The computer that runs GP-AI could not store this. Its disk may be full, or its database is not answering. "
                                       "Tell the person who runs it."}, 507)
    return JSONResponse({"detail": "Something went wrong and your change was not saved. Please try again."}, 500)


for r in (auth, patients, encounters, listening, interview, labs, limits, voices, heard_medicines, drishti, photos, admin):
    app.include_router(r.router, prefix="/api")


@app.get("/api/health", tags=["system"])
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "version": VERSION}


@app.get("/api/status", tags=["system"])
def status():
    """Asked by every open screen once a minute, signed in or not, so it never keeps a session alive and holds nothing private.

    `version` tells the screen that GP-AI was updated. `notice` is the text of `python -m app.manage notice "..."`."""
    return {"version": VERSION, "notice": read_notice()}

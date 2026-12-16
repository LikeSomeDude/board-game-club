"""Создание приложения FastAPI."""

import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app import auth
from app.routes import router
from app.services import OperationError


@asynccontextmanager
async def lifespan(app: FastAPI):
    await run_in_threadpool(auth.initialize_accounts)
    yield


app = FastAPI(
    title="Учёт выдачи и бронирования настольных игр",
    description="API студенческого клуба настольных игр.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(auth.router)
WEB_DIR = Path(__file__).with_name("web")
PAGES_DIR = Path(__file__).with_name("pages")
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


@app.get("/", include_in_schema=False)
def club_page(request: Request):
    account = auth.signed_in_account(request)
    page = "login.html" if account is None else (
        "index.html" if account["role"] == "admin" else "member.html"
    )
    return FileResponse(PAGES_DIR / page)


@app.middleware("http")
async def protect_browser_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and origin is not None
        and origin != f"{request.url.scheme}://{request.url.netloc}"
    ):
        return JSONResponse(status_code=403, content={"detail": "Запрос с другого сайта отклонён"})
    response = await call_next(request)
    if not request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(OperationError)
async def operation_error(request: Request, error: OperationError):
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request: Request, error: sqlite3.OperationalError):
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return JSONResponse(status_code=503, content={"detail": "База временно занята"})
    raise error

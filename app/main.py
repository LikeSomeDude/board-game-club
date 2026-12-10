"""Создание приложения FastAPI."""

import sqlite3
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.routes import router
from app.services import OperationError


app = FastAPI(
    title="Учёт выдачи и бронирования настольных игр",
    description="API студенческого клуба настольных игр.",
    version="0.1.0",
)
app.include_router(router)
WEB_DIR = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


@app.get("/", include_in_schema=False)
def club_page():
    return FileResponse(WEB_DIR / "index.html")


@app.exception_handler(OperationError)
async def operation_error(request: Request, error: OperationError):
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request: Request, error: sqlite3.OperationalError):
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return JSONResponse(status_code=503, content={"detail": "База временно занята"})
    raise error

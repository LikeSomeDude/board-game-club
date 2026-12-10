"""Создание приложения FastAPI."""

import sqlite3

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.routes import router
from app.services import OperationError


app = FastAPI(
    title="Учёт выдачи и бронирования настольных игр",
    description="API студенческого клуба настольных игр.",
    version="0.1.0",
)
app.include_router(router)


@app.exception_handler(OperationError)
async def operation_error(request: Request, error: OperationError):
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request: Request, error: sqlite3.OperationalError):
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    if code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return JSONResponse(status_code=503, content={"detail": "База временно занята"})
    raise error

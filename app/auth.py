"""Учётные записи, сеансы и разграничение доступа."""

import hashlib
import re
import secrets
import time
from hmac import compare_digest
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import db


router = APIRouter(tags=["Вход и личный кабинет"])
SESSION_COOKIE = "club_session"
SESSION_SECONDS = 8 * 60 * 60
ACCOUNT_SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "accounts.sql"


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=48)
    password: str = Field(min_length=1, max_length=128)


def initialize_accounts():
    schema = ACCOUNT_SCHEMA.read_text(encoding="utf-8-sig")
    with db.connect() as connection:
        connection.executescript(f"BEGIN IMMEDIATE;\n{schema}\nCOMMIT;")


def password_digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2
    )


def create_account(username, password, role, member_id=None):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,48}", username):
        raise ValueError("Логин должен содержать 3–48 латинских букв, цифр, точек, дефисов или подчёркиваний.")
    if not 12 <= len(password) <= 128:
        raise ValueError("Длина пароля должна быть от 12 до 128 символов.")
    salt = secrets.token_bytes(16)
    encoded = f"{salt.hex()}:{password_digest(password, salt).hex()}"
    with db.connect() as connection:
        connection.execute(
            "INSERT INTO accounts (username, password_hash, role, member_id) VALUES (?, ?, ?, ?)",
            (username, encoded, role, member_id),
        )


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def signed_in_account(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    with db.connect() as connection:
        return connection.execute(
            """
            SELECT a.id, a.username, a.role, a.member_id, m.name
            FROM sessions AS s JOIN accounts AS a ON a.id = s.account_id
            LEFT JOIN members AS m ON m.id = a.member_id
            WHERE s.token_hash = ? AND s.expires_at > ?
            """,
            (token_digest(token), int(time.time())),
        ).fetchone()


def require_account(request: Request):
    account = signed_in_account(request)
    if account is None:
        raise HTTPException(401, "Войди в учётную запись")
    return dict(account)


def require_admin(account: Annotated[dict, Depends(require_account)]):
    if account["role"] != "admin":
        raise HTTPException(403, "Этот раздел доступен администратору")
    return account


@router.post("/auth/login")
def login(payload: LoginInput, request: Request, response: Response):
    with db.connect() as connection:
        account = connection.execute(
            "SELECT id, role, password_hash FROM accounts WHERE username = ?",
            (payload.username.strip().lower(),),
        ).fetchone()

        encoded = account["password_hash"] if account else f"{'00' * 16}:{'00' * 64}"
        salt, expected = encoded.split(":")
        calculated = password_digest(payload.password, bytes.fromhex(salt))
        if not compare_digest(calculated, bytes.fromhex(expected)) or account is None:
            raise HTTPException(401, "Неверный логин или пароль")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with db.transaction(connection):
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            previous = request.cookies.get(SESSION_COOKIE)
            if previous:
                connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest(previous),))
            connection.execute(
                "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
                (token_digest(token), account["id"], now + SESSION_SECONDS),
            )
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
        samesite="strict", secure=request.url.scheme == "https",
    )
    return {"role": account["role"]}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with db.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest(token),))
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")


@router.get("/me")
def member_dashboard(account: Annotated[dict, Depends(require_account)]):
    if account["role"] != "member":
        raise HTTPException(403, "Личный кабинет доступен участнику клуба")
    member_id = account["member_id"]
    with db.connect() as connection:
        loans = connection.execute(
            """
            SELECT g.title, c.inventory_number, l.due_on, l.returned_on
            FROM loans AS l JOIN copies AS c ON c.id = l.copy_id
            JOIN games AS g ON g.id = c.game_id
            WHERE l.member_id = ?
            ORDER BY l.returned_on IS NOT NULL, l.issued_on DESC, l.id DESC
            """,
            (member_id,),
        )
        reservations = connection.execute(
            """
            SELECT g.title, r.created_at, r.status
            FROM reservations AS r JOIN games AS g ON g.id = r.game_id
            WHERE r.member_id = ?
            ORDER BY r.status != 'queued', r.created_at DESC, r.id DESC
            """,
            (member_id,),
        )
        return {
            "name": account["name"],
            "member_id": member_id,
            "loans": [dict(row) for row in loans],
            "reservations": [dict(row) for row in reservations],
        }

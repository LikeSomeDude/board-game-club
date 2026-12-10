"""Соединения и транзакции SQLite."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent.parent / "data" / "club.db"


@contextmanager
def connect(path=None, *, create=False):
    database = Path(path if path is not None else DATABASE_PATH).resolve()
    mode = "rwc" if create else "rw"
    with closing(sqlite3.connect(f"{database.as_uri()}?mode={mode}", uri=True,
                                 isolation_level=None)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection


@contextmanager
def transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise

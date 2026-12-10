import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app import db, services


def test_database_constraints(database):
    with db.connect() as connection:
        connection.execute(
            "INSERT INTO loans (copy_id, member_id, issued_on, due_on) VALUES (1, 1, '2026-01-01', '2026-01-02')"
        )
        for values in (
            (1, 2, "2026-01-01", "2026-01-02"),
            (2, 999, "2026-01-01", "2026-01-02"),
            (2, 1, "2026-01-02", "2026-01-01"),
            (2, 1, "2026-02-30", "2026-03-03"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO loans (copy_id, member_id, issued_on, due_on) VALUES (?, ?, ?, ?)",
                    values,
                )


def test_issue_rolls_back_if_reservation_update_fails(database):
    with db.connect() as connection:
        services.add_reservation(connection, 1, 1)
        connection.execute(
            """
            CREATE TEMP TRIGGER fail_reservation BEFORE UPDATE ON reservations
            BEGIN SELECT RAISE(ABORT, 'test failure'); END
            """
        )
        with pytest.raises(sqlite3.IntegrityError, match="test failure"):
            services.issue_copy(connection, 1, 1, date.today())

    with db.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0
        assert connection.execute("SELECT status FROM reservations").fetchone()[0] == "queued"


def test_concurrent_issue(database):
    def issue(member_id):
        with db.connect() as connection:
            try:
                services.issue_copy(connection, 1, member_id, date.today())
            except services.OperationError as error:
                return error.status_code
            return 201

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(issue, (1, 2))) == [201, 409]

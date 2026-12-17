from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth, db, routes
from app.main import app


@pytest.fixture
def admin_login(database):
    password = "test-admin-passphrase"
    auth.create_account("admin", password, "admin")
    return {"username": "admin", "password": password}


def test_queue_return_and_maintenance(admin_login):
    today = date.today().isoformat()
    with TestClient(app) as client:
        assert client.post("/auth/login", json=admin_login).status_code == 200
        assert len(client.get("/games").json()) == 2
        for member_id in (1, 2):
            assert client.post("/reservations", json={"game_id": 1, "member_id": member_id}).status_code == 201
        assert client.post("/reservations", json={"game_id": 1, "member_id": 1}).status_code == 409

        loan = {"copy_id": 1, "member_id": 2, "due_on": today}
        assert client.post("/loans", json=loan).status_code == 409
        first = client.get("/games/1/queue").json()[0]
        assert client.post(f"/reservations/{first['id']}/cancel").json()["status"] == "cancelled"

        response = client.post("/loans", json=loan)
        assert response.status_code == 201
        loan_id = response.json()["id"]
        assert client.get("/games/1/queue").json() == []
        assert client.post("/loans", json=loan).status_code == 409
        assert client.get("/reports/overdue").json() == []

        response = client.post(f"/loans/{loan_id}/return", json={"damaged": True})
        assert response.json()["returned_on"] == today
        assert client.post("/loans", json=loan).status_code == 409
        assert client.get("/copies", params={"status": "maintenance"}).json()[0]["id"] == 1
        assert client.patch("/copies/1", json={"status": "usable"}).status_code == 200
        assert client.post("/loans", json=loan).status_code == 201

        assert len(client.get("/members/2/loans").json()) == 2
        report = client.get("/reports/popularity", params={"start": today, "end": today})
        assert report.json()[0]["loan_count"] == 2


def test_catalog_validation(admin_login):
    with TestClient(app) as client:
        assert client.post("/auth/login", json=admin_login).status_code == 200
        assert client.post("/games", json={"title": "   "}).status_code == 422
        assert client.post("/games", json={"title": "Шахматы"}).status_code == 201
        assert len(client.get("/games", params={"title": "ШАХ"}).json()) == 1
        assert client.post("/copies", json={"game_id": 999, "inventory_number": "NEW"}).status_code == 404
        assert client.post("/copies", json={"game_id": 1, "inventory_number": "BG-001"}).status_code == 409
        assert client.post("/members", json={"name": "Ирина"}).status_code == 201


def test_admin_filters_members_and_catalog(admin_login):
    today = date.today()
    yesterday = today - timedelta(days=1)
    with db.connect() as connection:
        connection.execute("UPDATE copies SET status = 'maintenance' WHERE id = 2")
        connection.executemany(
            "INSERT INTO loans (copy_id, member_id, issued_on, due_on, returned_on) VALUES (?, ?, ?, ?, ?)",
            [
                (1, 1, yesterday.isoformat(), yesterday.isoformat(), None),
                (3, 2, yesterday.isoformat(), today.isoformat(), None),
                (4, 3, yesterday.isoformat(), yesterday.isoformat(), today.isoformat()),
            ],
        )
        connection.executemany(
            "INSERT INTO reservations (game_id, member_id, status) VALUES (?, ?, ?)",
            [(1, 1, "queued"), (2, 2, "cancelled"), (2, 3, "fulfilled")],
        )

    with TestClient(app) as client:
        assert client.get("/members", params={"has_overdue": True}).status_code == 401
        assert client.post("/auth/login", json=admin_login).status_code == 200
        members = client.get("/members", params={
            "open_loan_count": 1, "has_overdue": True, "has_reservations": True,
        })
        assert [row["id"] for row in members.json()] == [1]
        members = client.get("/members", params={"open_loan_count": 1, "has_overdue": False})
        assert [row["id"] for row in members.json()] == [2]
        members = client.get("/members", params={
            "open_loan_count": 0, "has_overdue": False, "has_reservations": False,
        })
        assert [row["id"] for row in members.json()] == [3]
        assert client.get("/members", params={"open_loan_count": -1}).status_code == 422
        assert client.get("/members", params={"open_loan_count": 1.5}).status_code == 422

        games = client.get("/games", params={"has_free_copies": False, "has_queue": True}).json()
        assert [(row["id"], row["free_copies"], row["queue_length"]) for row in games] == [(1, 0, 1)]
        games = client.get("/games", params={"has_free_copies": True, "has_queue": False}).json()
        assert [(row["id"], row["free_copies"], row["queue_length"]) for row in games] == [(2, 1, 0)]
        games = client.get("/games", params={"title": "ДИК", "has_free_copies": True, "has_queue": True})
        assert games.json() == []
        assert [row["id"] for row in client.get("/members").json()] == [1, 2, 3]
        assert [row["id"] for row in client.get("/games").json()] == [1, 2]


def test_open_loan_becomes_overdue_the_day_after_due_date(admin_login, monkeypatch):
    class ReportDate(date):
        current = date(2026, 12, 9)

        @classmethod
        def today(cls):
            return cls.current

    monkeypatch.setattr(routes, "date", ReportDate)
    with db.connect() as connection:
        connection.executemany(
            """
            INSERT INTO loans (copy_id, member_id, issued_on, due_on, returned_on)
            VALUES (?, 1, '2026-12-01', '2026-12-09', ?)
            """,
            [(1, None), (2, "2026-12-09")],
        )

    with TestClient(app) as client:
        assert client.post("/auth/login", json=admin_login).status_code == 200
        on_due_date = client.get("/reports/overdue")
        assert on_due_date.status_code == 200
        assert on_due_date.json() == []

        ReportDate.current = date(2026, 12, 10)
        next_day = client.get("/reports/overdue")
        assert next_day.status_code == 200
        assert [loan["copy_id"] for loan in next_day.json()] == [1]


def test_popularity_counts_both_period_boundaries_and_excludes_other_dates(admin_login):
    with db.connect() as connection:
        connection.executemany(
            """
            INSERT INTO loans (copy_id, member_id, issued_on, due_on, returned_on)
            VALUES (?, 1, ?, ?, ?)
            """,
            [
                (1, "2026-12-01", "2026-12-01", "2026-12-01"),
                (1, "2026-12-02", "2026-12-02", "2026-12-02"),
                (2, "2026-12-04", "2026-12-04", "2026-12-04"),
                (2, "2026-12-05", "2026-12-05", "2026-12-05"),
                (3, "2026-12-03", "2026-12-03", "2026-12-03"),
            ],
        )

    with TestClient(app) as client:
        assert client.post("/auth/login", json=admin_login).status_code == 200
        report = client.get(
            "/reports/popularity", params={"start": "2026-12-02", "end": "2026-12-04"}
        )
        assert report.status_code == 200
        assert [(row["game_id"], row["loan_count"]) for row in report.json()] == [(1, 2), (2, 1)]


def test_member_can_only_read_own_loans_and_reservations(database, admin_login):
    password = "test-member-passphrase"
    auth.create_account("member", password, "member", member_id=1)
    with db.connect() as connection:
        connection.executemany(
            "INSERT INTO loans (copy_id, member_id, issued_on, due_on) VALUES (?, ?, '2026-12-01', '2026-12-10')",
            [(1, 1), (2, 2)],
        )
        connection.executemany(
            "INSERT INTO reservations (game_id, member_id) VALUES (?, ?)",
            [(1, 1), (2, 2)],
        )

    with TestClient(app) as client:
        assert client.get("/me").status_code == 401
        assert client.get("/members").status_code == 401
        assert client.post("/auth/login", json={"username": "member", "password": "wrong"}).status_code == 401
        login = client.post("/auth/login", json={"username": "member", "password": password})
        assert login.json() == {"role": "member"}
        assert "HttpOnly" in login.headers["set-cookie"]
        session = client.cookies.get(auth.SESSION_COOKIE)

        dashboard = client.get("/me", params={"member_id": 2}).json()
        assert dashboard["member_id"] == 1
        assert [row["inventory_number"] for row in dashboard["loans"]] == ["BG-001"]
        assert dashboard["loans"][0]["due_on"] == "2026-12-10"
        assert [row["title"] for row in dashboard["reservations"]] == [dashboard["loans"][0]["title"]]
        assert client.get("/members/2/loans").status_code == 403
        assert client.get("/members").status_code == 403
        assert client.get("/games/2/queue").status_code == 403
        assert client.post("/loans", json={"copy_id": 3, "member_id": 1, "due_on": "2026-12-20"}).status_code == 403
        assert client.post("/loans/1/return", json={}).status_code == 403

        assert client.post("/auth/logout").status_code == 204
        client.cookies.set(auth.SESSION_COOKIE, session)
        assert client.get("/me").status_code == 401
        client.cookies.clear()
        assert client.post("/auth/login", json=admin_login).status_code == 200
        assert client.get("/members/2/loans").status_code == 200
        assert client.get("/me").status_code == 403
        assert client.post("/loans/1/return", json={}, headers={"Origin": "https://example.com"}).status_code == 403


def test_existing_database_gets_account_tables_without_losing_club_data(database):
    with db.connect() as connection:
        connection.execute("DROP TABLE sessions")
        connection.execute("DROP TABLE accounts")
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        with db.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 3
            assert connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0

from datetime import date

from fastapi.testclient import TestClient

from app import db, routes
from app.main import app


def test_queue_return_and_maintenance(database):
    today = date.today().isoformat()
    with TestClient(app) as client:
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


def test_catalog_validation(database):
    with TestClient(app) as client:
        assert client.post("/games", json={"title": "   "}).status_code == 422
        assert client.post("/games", json={"title": "Шахматы"}).status_code == 201
        assert len(client.get("/games", params={"title": "ШАХ"}).json()) == 1
        assert client.post("/copies", json={"game_id": 999, "inventory_number": "NEW"}).status_code == 404
        assert client.post("/copies", json={"game_id": 1, "inventory_number": "BG-001"}).status_code == 409
        assert client.post("/members", json={"name": "Ирина"}).status_code == 201


def test_open_loan_becomes_overdue_the_day_after_due_date(database, monkeypatch):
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
        on_due_date = client.get("/reports/overdue")
        assert on_due_date.status_code == 200
        assert on_due_date.json() == []

        ReportDate.current = date(2026, 12, 10)
        next_day = client.get("/reports/overdue")
        assert next_day.status_code == 200
        assert [loan["copy_id"] for loan in next_day.json()] == [1]


def test_popularity_counts_both_period_boundaries_and_excludes_other_dates(database):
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
        report = client.get(
            "/reports/popularity", params={"start": "2026-12-02", "end": "2026-12-04"}
        )
        assert report.status_code == 200
        assert [(row["game_id"], row["loan_count"]) for row in report.json()] == [(1, 2), (2, 1)]

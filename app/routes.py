"""HTTP-интерфейс каталога, выдач, бронирований и отчётов."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app import db, schemas, services
from app.auth import require_admin


router = APIRouter(dependencies=[Depends(require_admin)])
RecordId = Annotated[int, Path(gt=0, le=2**63 - 1)]


@router.post("/games", status_code=201, response_model=schemas.Game, tags=["Каталог"])
def add_game(payload: schemas.GameInput):
    with db.connect() as connection:
        return dict(connection.execute(
            "INSERT INTO games (title) VALUES (?) RETURNING *", (payload.title,)
        ).fetchone())


@router.get("/games", response_model=list[schemas.CatalogGame], tags=["Каталог"])
def list_games(title: str = "", has_free_copies: bool | None = None, has_queue: bool | None = None):
    with db.connect() as connection:
        rows = connection.execute(
            """
            WITH catalog AS (
              SELECT g.id, g.title,
                (SELECT COUNT(*) FROM copies AS c
                 WHERE c.game_id = g.id AND c.status = 'usable'
                   AND NOT EXISTS (
                     SELECT 1 FROM loans AS l WHERE l.copy_id = c.id AND l.returned_on IS NULL
                   )) AS free_copies,
                (SELECT COUNT(*) FROM reservations AS r
                 WHERE r.game_id = g.id AND r.status = 'queued') AS queue_length
              FROM games AS g
            )
            SELECT * FROM catalog
            WHERE (:free IS NULL OR (free_copies > 0) = :free)
              AND (:queue IS NULL OR (queue_length > 0) = :queue)
            ORDER BY id
            """,
            {"free": has_free_copies, "queue": has_queue},
        )
        search = title.strip().casefold()
        return [dict(row) for row in rows if search in row["title"].casefold()]


@router.post("/copies", status_code=201, response_model=schemas.Copy, tags=["Каталог"])
def add_copy(payload: schemas.CopyInput):
    with db.connect() as connection, db.transaction(connection):
        services.require_record(
            connection.execute("SELECT id FROM games WHERE id = ?", (payload.game_id,)).fetchone(),
            "Игра не найдена",
        )
        row = connection.execute(
            """
            INSERT INTO copies (game_id, inventory_number) VALUES (?, ?)
            ON CONFLICT(inventory_number) DO NOTHING RETURNING *
            """,
            (payload.game_id, payload.inventory_number),
        ).fetchone()
        if row is None:
            raise services.OperationError(409, "Инвентарный номер уже используется")
        return dict(row)


@router.get("/copies", response_model=list[schemas.Copy], tags=["Каталог"])
def list_copies(status: Literal["usable", "maintenance"] | None = None, available_only: bool = False):
    with db.connect() as connection:
        return [dict(row) for row in connection.execute(
            """
            SELECT c.* FROM copies AS c
            WHERE (? IS NULL OR c.status = ?)
              AND (NOT ? OR (
                c.status = 'usable'
                AND NOT EXISTS (
                    SELECT 1 FROM loans AS l WHERE l.copy_id = c.id AND l.returned_on IS NULL
                )
              ))
            ORDER BY c.id
            """,
            (status, status, available_only),
        )]


@router.patch("/copies/{copy_id}", response_model=schemas.Copy, tags=["Каталог"])
def change_copy_status(copy_id: RecordId, payload: schemas.CopyStatusInput):
    with db.connect() as connection:
        return services.set_copy_status(connection, copy_id, payload.status)


@router.post("/members", status_code=201, response_model=schemas.Member, tags=["Участники"])
def register_member(payload: schemas.MemberInput):
    with db.connect() as connection:
        return dict(connection.execute(
            "INSERT INTO members (name) VALUES (?) RETURNING *", (payload.name,)
        ).fetchone())


@router.get("/members", response_model=list[schemas.Member], tags=["Участники"])
def list_members(
    open_loan_count: Annotated[int | None, Query(ge=0, le=2**63 - 1)] = None,
    has_overdue: bool | None = None,
    has_reservations: bool | None = None,
):
    with db.connect() as connection:
        return [dict(row) for row in connection.execute(
            """
            SELECT m.id, m.name FROM members AS m
            WHERE (:loan_count IS NULL OR :loan_count = (
                SELECT COUNT(*) FROM loans AS l
                WHERE l.member_id = m.id AND l.returned_on IS NULL
            ))
              AND (:overdue IS NULL OR :overdue = EXISTS (
                SELECT 1 FROM loans AS l
                WHERE l.member_id = m.id AND l.returned_on IS NULL AND l.due_on < :today
            ))
              AND (:reservations IS NULL OR :reservations = EXISTS (
                SELECT 1 FROM reservations AS r
                WHERE r.member_id = m.id AND r.status = 'queued'
            ))
            ORDER BY m.id
            """,
            {
                "loan_count": open_loan_count,
                "overdue": has_overdue,
                "reservations": has_reservations,
                "today": date.today().isoformat(),
            },
        )]


@router.get("/members/{member_id}/loans", response_model=list[schemas.Loan], tags=["Участники"])
def member_history(member_id: RecordId):
    with db.connect() as connection:
        services.require_record(
            connection.execute("SELECT id FROM members WHERE id = ?", (member_id,)).fetchone(),
            "Участник не найден",
        )
        return [dict(row) for row in connection.execute(
            "SELECT * FROM loans WHERE member_id = ? ORDER BY issued_on DESC, id DESC",
            (member_id,),
        )]


@router.post("/reservations", status_code=201, response_model=schemas.Reservation, tags=["Бронирования"])
def reserve_game(payload: schemas.ReservationInput):
    with db.connect() as connection:
        return services.add_reservation(connection, payload.game_id, payload.member_id)


@router.get("/games/{game_id}/queue", response_model=list[schemas.Reservation], tags=["Бронирования"])
def game_queue(game_id: RecordId):
    with db.connect() as connection:
        services.require_record(
            connection.execute("SELECT id FROM games WHERE id = ?", (game_id,)).fetchone(),
            "Игра не найдена",
        )
        return [dict(row) for row in connection.execute(
            """
            SELECT * FROM reservations WHERE game_id = ? AND status = 'queued'
            ORDER BY created_at, id
            """,
            (game_id,),
        )]


@router.post("/reservations/{reservation_id}/cancel", response_model=schemas.Reservation, tags=["Бронирования"])
def cancel_reservation(reservation_id: RecordId):
    with db.connect() as connection:
        return services.cancel_reservation(connection, reservation_id)


@router.post("/loans", status_code=201, response_model=schemas.Loan, tags=["Выдачи"])
def issue_copy(payload: schemas.LoanInput):
    with db.connect() as connection:
        return services.issue_copy(connection, payload.copy_id, payload.member_id, payload.due_on)


@router.post("/loans/{loan_id}/return", response_model=schemas.Loan, tags=["Выдачи"])
def return_copy(loan_id: RecordId, payload: schemas.ReturnInput):
    with db.connect() as connection:
        return services.return_copy(connection, loan_id, payload.damaged)


@router.get("/reports/overdue", response_model=list[schemas.OverdueLoan], tags=["Отчёты"])
def overdue():
    with db.connect() as connection:
        return [dict(row) for row in connection.execute(
            """
            SELECT l.*, m.name AS member_name, g.title AS game_title, c.inventory_number
            FROM loans AS l JOIN members AS m ON m.id = l.member_id
            JOIN copies AS c ON c.id = l.copy_id JOIN games AS g ON g.id = c.game_id
            WHERE l.returned_on IS NULL AND l.due_on < ?
            ORDER BY l.due_on, l.id
            """,
            (date.today().isoformat(),),
        )]


@router.get("/reports/popularity", response_model=list[schemas.PopularityEntry], tags=["Отчёты"])
def popularity(start: date, end: date):
    if end < start:
        raise services.OperationError(422, "Конец периода не может быть раньше начала")
    with db.connect() as connection:
        return [dict(row) for row in connection.execute(
            """
            SELECT g.id AS game_id, g.title, COUNT(*) AS loan_count
            FROM games AS g JOIN copies AS c ON c.game_id = g.id JOIN loans AS l ON l.copy_id = c.id
            WHERE l.issued_on BETWEEN ? AND ?
            GROUP BY g.id, g.title ORDER BY loan_count DESC, g.id
            """,
            (start.isoformat(), end.isoformat()),
        )]

"""Правила выдачи, возврата, бронирования и обслуживания."""

from datetime import date

from app.db import transaction


class OperationError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def require_record(row, message):
    if row is None:
        raise OperationError(404, message)
    return row


def add_reservation(connection, game_id, member_id):
    with transaction(connection):
        require_record(connection.execute("SELECT id FROM games WHERE id = ?", (game_id,)).fetchone(),
                       "Игра не найдена")
        require_record(connection.execute("SELECT id FROM members WHERE id = ?", (member_id,)).fetchone(),
                       "Участник не найден")
        reservation = connection.execute(
            """
            INSERT INTO reservations (game_id, member_id) VALUES (?, ?)
            ON CONFLICT(game_id, member_id) WHERE status = 'queued' DO NOTHING
            RETURNING *
            """,
            (game_id, member_id),
        ).fetchone()
        if reservation is None:
            raise OperationError(409, "У участника уже есть активное бронирование этой игры")
        return dict(reservation)


def cancel_reservation(connection, reservation_id):
    with transaction(connection):
        reservation = require_record(
            connection.execute("SELECT status FROM reservations WHERE id = ?", (reservation_id,)).fetchone(),
            "Бронирование не найдено",
        )
        if reservation["status"] != "queued":
            raise OperationError(409, "Отменить можно только активное бронирование")
        return dict(connection.execute(
            "UPDATE reservations SET status = 'cancelled' WHERE id = ? RETURNING *",
            (reservation_id,),
        ).fetchone())


def get_copy(connection, copy_id):
    return require_record(
        connection.execute("SELECT * FROM copies WHERE id = ?", (copy_id,)).fetchone(),
        "Экземпляр не найден",
    )


def has_open_loan(connection, copy_id):
    return connection.execute(
        "SELECT 1 FROM loans WHERE copy_id = ? AND returned_on IS NULL", (copy_id,)
    ).fetchone() is not None


def issue_copy(connection, copy_id, member_id, due_on):
    with transaction(connection):
        issued_on = date.today()
        if due_on < issued_on:
            raise OperationError(422, "Срок возврата не может быть раньше даты выдачи")

        copy = get_copy(connection, copy_id)
        require_record(connection.execute("SELECT id FROM members WHERE id = ?", (member_id,)).fetchone(),
                       "Участник не найден")
        if copy["status"] != "usable" or has_open_loan(connection, copy_id):
            raise OperationError(409, "Экземпляр недоступен для выдачи")

        reservation = connection.execute(
            """
            SELECT id, member_id FROM reservations
            WHERE game_id = ? AND status = 'queued'
            ORDER BY created_at, id LIMIT 1
            """,
            (copy["game_id"],),
        ).fetchone()
        if reservation is not None and reservation["member_id"] != member_id:
            raise OperationError(409, "Выдать игру можно первому участнику в очереди")

        loan = connection.execute(
            "INSERT INTO loans (copy_id, member_id, issued_on, due_on) VALUES (?, ?, ?, ?) RETURNING *",
            (copy_id, member_id, issued_on.isoformat(), due_on.isoformat()),
        ).fetchone()
        if reservation is not None:
            connection.execute(
                "UPDATE reservations SET status = 'fulfilled' WHERE id = ?", (reservation["id"],)
            )
        return dict(loan)


def return_copy(connection, loan_id, damaged):
    with transaction(connection):
        loan = require_record(
            connection.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone(),
            "Выдача не найдена",
        )
        if loan["returned_on"] is not None:
            raise OperationError(409, "Выдача уже закрыта")
        returned = connection.execute(
            "UPDATE loans SET returned_on = ? WHERE id = ? RETURNING *",
            (date.today().isoformat(), loan_id),
        ).fetchone()
        if damaged:
            connection.execute(
                "UPDATE copies SET status = 'maintenance' WHERE id = ?", (loan["copy_id"],)
            )
        return dict(returned)


def set_copy_status(connection, copy_id, status):
    with transaction(connection):
        get_copy(connection, copy_id)
        if status == "maintenance" and has_open_loan(connection, copy_id):
            raise OperationError(409, "Сначала оформите возврат экземпляра")
        return dict(connection.execute(
            "UPDATE copies SET status = ? WHERE id = ? RETURNING *", (status, copy_id)
        ).fetchone())

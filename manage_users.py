"""Создать учётную запись клуба в локальной базе."""

import argparse
import sqlite3
from getpass import getpass

from app import auth


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("admin", "member"))
    parser.add_argument("username")
    parser.add_argument("--member-id", type=int)
    args = parser.parse_args()
    if args.role == "member" and args.member_id is None:
        parser.error("Укажи --member-id существующего участника.")
    if args.role == "admin" and args.member_id is not None:
        parser.error("Для администратора --member-id не используется.")
    password = getpass("Пароль (от 12 символов): ")
    if password != getpass("Повтори пароль: "):
        parser.error("Пароли не совпадают.")
    try:
        auth.initialize_accounts()
        auth.create_account(args.username, password, args.role, args.member_id)
    except ValueError as error:
        parser.error(str(error))
    except sqlite3.IntegrityError:
        parser.error("Логин или участник уже привязан к учётной записи, либо участник не найден.")
    print("Учётная запись создана.")


if __name__ == "__main__":
    main()

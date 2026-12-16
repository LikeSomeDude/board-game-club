"""Создание схемы и загрузка демонстрационных данных."""

import argparse
import sqlite3
from pathlib import Path

from app import db


def initialize(path, *, seed=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sql_dir = Path(__file__).resolve().parent / "sql"
    schema = (sql_dir / "schema.sql").read_text(encoding="utf-8-sig")
    accounts = (sql_dir / "accounts.sql").read_text(encoding="utf-8-sig")
    sample_data = (sql_dir / "seed.sql").read_text(encoding="utf-8-sig") if seed else ""
    with db.connect(path, create=True) as connection:
        connection.executescript(f"BEGIN IMMEDIATE;\n{schema}\n{accounts}\n{sample_data}\nCOMMIT;")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=db.DATABASE_PATH)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    try:
        initialize(args.path, seed=args.seed)
    except sqlite3.Error as error:
        parser.exit(1, f"Не удалось создать базу: {error}\n")
    print(f"База создана: {args.path}")

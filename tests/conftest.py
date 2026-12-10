"""Изолированная база для каждого теста."""

import pytest

from app import db
from init_db import initialize


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "club.db"
    initialize(path, seed=True)
    monkeypatch.setattr(db, "DATABASE_PATH", path)
    return path

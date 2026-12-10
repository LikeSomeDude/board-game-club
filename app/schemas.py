"""Входные данные API."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Identifier = Annotated[int, Field(gt=0, le=2**63 - 1)]


class GameInput(BaseModel):
    title: NonemptyText


class CopyInput(BaseModel):
    game_id: Identifier
    inventory_number: NonemptyText


class MemberInput(BaseModel):
    name: NonemptyText


class ReservationInput(BaseModel):
    game_id: Identifier
    member_id: Identifier


class LoanInput(BaseModel):
    copy_id: Identifier
    member_id: Identifier
    due_on: date


class ReturnInput(BaseModel):
    damaged: bool = False


class CopyStatusInput(BaseModel):
    status: Literal["usable", "maintenance"]


class Game(GameInput):
    id: int


class CatalogGame(Game):
    free_copies: int
    queue_length: int


class Copy(CopyInput, CopyStatusInput):
    id: int


class Member(MemberInput):
    id: int


class Reservation(ReservationInput):
    id: int
    created_at: str
    status: Literal["queued", "fulfilled", "cancelled"]


class Loan(LoanInput):
    id: int
    issued_on: date
    returned_on: date | None


class OverdueLoan(Loan):
    member_name: str
    game_title: str
    inventory_number: str


class PopularityEntry(BaseModel):
    game_id: int
    title: str
    loan_count: int

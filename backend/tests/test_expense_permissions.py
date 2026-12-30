import asyncio
import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException

from models import EventMember, EventRole, Expense
from routers.expenses import get_editable_expense
from schemas.expenses import ExpenseCreate, ExpenseUpdate


class FakeSession:
    """Finds the one expense it was given, whatever the query is."""

    def __init__(self, expense):
        self.expense = expense

    async def exec(self, statement):
        return self

    def first(self):
        return self.expense


def open_for_editing(user_id, role, expense):
    member = EventMember(event_id=uuid.uuid4(), user_id=user_id, role=role)
    return asyncio.run(get_editable_expense(member.event_id, uuid.uuid4(), member, FakeSession(expense)))


@pytest.fixture
def expense():
    # cy entered an expense that ben paid for
    return Expense(created_by="cy", paid_by="ben", amount=Decimal("10.00"), description="Dinner", split_type="equal")


@pytest.mark.parametrize(
    "user_id, role",
    [("cy", EventRole.guest), ("ben", EventRole.guest), ("ana", EventRole.organizer)],
)
def test_creator_payer_and_organizer_can_change_it(expense, user_id, role):
    assert open_for_editing(user_id, role, expense) is expense


def test_other_guests_cannot_change_it(expense):
    with pytest.raises(HTTPException) as error:
        open_for_editing("dan", EventRole.guest, expense)
    assert error.value.status_code == 403


def test_missing_expense_is_a_404():
    with pytest.raises(HTTPException) as error:
        open_for_editing("ana", EventRole.organizer, None)
    assert error.value.status_code == 404


def test_clients_cannot_set_created_by():
    new = ExpenseCreate(amount="10.00", description="Dinner", created_by="someone_else")
    edit = ExpenseUpdate(created_by="someone_else")
    assert "created_by" not in new.model_dump()
    assert "created_by" not in edit.model_dump()

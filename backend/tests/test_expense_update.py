from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from models import Expense, ExpenseShare
from schemas.expenses import ExpenseUpdate
from services.expenses import apply_update
from services.settlement import split_equally


def saved(split_type, shares):
    return Expense(
        paid_by="ana", amount=D("10.00"), currency="USD", description="Dinner", split_type=split_type,
        shares=[ExpenseShare(user_id=u, amount_owed=D(a)) for u, a in shares.items()],
    )


@pytest.fixture
def equal():
    return saved("equal", {"ana": "3.33", "ben": "3.34", "cy": "3.33"})


@pytest.fixture
def custom():
    return saved("custom", {"ana": "4.00", "ben": "6.00"})


def edit(expense, **changes):
    return apply_update(expense, ExpenseUpdate(**changes))


@pytest.mark.parametrize("changes", [{}, {"description": "Lunch"}, {"amount": "10.00"}, {"amount": None, "paid_by": None}])
def test_unrelated_edits_do_not_change_what_anyone_owes(equal, custom, changes):
    result = edit(equal, **changes)
    assert result.paid_by == "ana"
    assert split_equally(result.amount, result.participants) == {s.user_id: s.amount_owed for s in equal.shares}

    result = edit(custom, **changes)
    assert {s.user_id: s.amount_owed for s in result.shares} == {"ana": D("4.00"), "ben": D("6.00")}


def test_new_amount_is_split_between_the_same_people(equal):
    result = edit(equal, amount="30.00")
    assert result.amount == D("30.00")
    assert set(result.participants) == {"ana", "ben", "cy"}


def test_participants_can_be_replaced(equal):
    assert edit(equal, participants=["ben"]).participants == ["ben"]


def test_switching_split_type(equal, custom):
    assert set(edit(custom, split_type="equal").participants) == {"ana", "ben"}
    shares = [{"user_id": "ben", "amount_owed": "10.00"}]
    assert edit(equal, split_type="custom", shares=shares).shares[0].user_id == "ben"


def test_custom_split_can_change_amount_and_shares_together(custom):
    result = edit(custom, amount="5.00", shares=[{"user_id": "ben", "amount_owed": "5.00"}])
    assert result.amount == D("5.00") and len(result.shares) == 1


@pytest.mark.parametrize(
    "kind, changes",
    [
        ("custom", {"amount": "11.00"}),  # shares no longer add up
        ("custom", {"participants": ["ana"]}),
        ("equal", {"split_type": "custom"}),  # no shares given
        ("equal", {"shares": [{"user_id": "ana", "amount_owed": "10.00"}]}),
        ("equal", {"participants": []}),
        ("equal", {"currency": "usd"}),
        ("equal", {"description": ""}),
    ],
)
def test_edits_follow_the_same_rules_as_new_expenses(request, kind, changes):
    with pytest.raises(ValidationError):
        edit(request.getfixturevalue(kind), **changes)

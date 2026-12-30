import random
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from models import Expense, ExpenseShare
from schemas.expenses import ExpenseCreate
from services.settlement import net_balances, simplify_debts, split_equally


def expense(paid_by, amount, shares, currency="USD"):
    return Expense(
        paid_by=paid_by, amount=D(amount), currency=currency,
        shares=[ExpenseShare(user_id=u, amount_owed=D(a)) for u, a in shares.items()],
    )


def apply(balances, transfers):
    after = dict(balances)
    for t in transfers:
        after[t.from_user_id] += t.amount
        after[t.to_user_id] -= t.amount
    return after


@pytest.mark.parametrize(
    "amount, people, expected",
    [
        ("9.00", "abc", ["3.00", "3.00", "3.00"]),
        ("10.00", "abc", ["3.34", "3.33", "3.33"]),
        ("0.02", "abc", ["0.01", "0.01", "0.00"]),
        ("5.00", "a", ["5.00"]),
        ("99999999.99", "ab", ["50000000.00", "49999999.99"]),
    ],
)
def test_equal_split_never_loses_a_cent(amount, people, expected):
    shares = split_equally(D(amount), list(people))
    assert list(shares.values()) == [D(e) for e in expected]
    assert sum(shares.values()) == D(amount)


def test_balances_are_paid_minus_owed():
    balances = net_balances([
        expense("ana", "30.00", {"ana": "10.00", "ben": "10.00", "cy": "10.00"}),
        expense("ben", "12.00", {"ana": "12.00"}),
    ])
    assert balances == {"USD": {"ana": D("8.00"), "ben": D("2.00"), "cy": D("-10.00")}}


def test_currencies_are_never_mixed():
    balances = net_balances([
        expense("ana", "10.00", {"ben": "10.00"}, "USD"),
        expense("ben", "10.00", {"ana": "10.00"}, "EUR"),
    ])
    assert balances["USD"] == {"ana": D("10.00"), "ben": D("-10.00")}
    assert balances["EUR"] == {"ana": D("-10.00"), "ben": D("10.00")}


def test_chain_of_debts_collapses_to_one_payment():
    # ana owes ben, ben owes cy the same amount: ana can just pay cy
    balances = net_balances([
        expense("ben", "10.00", {"ana": "10.00"}),
        expense("cy", "10.00", {"ben": "10.00"}),
    ])["USD"]
    assert simplify_debts(balances) == [("ana", "cy", D("10.00"))]


@pytest.mark.parametrize("balances", [{}, {"ana": D("0.00")}])
def test_nothing_to_settle(balances):
    assert simplify_debts(balances) == []


def test_unbalanced_input_is_rejected():
    with pytest.raises(ValueError):
        simplify_debts({"ana": D("10.00"), "ben": D("-9.00")})


@pytest.mark.parametrize("seed", range(50))
def test_random_events_always_settle(seed):
    rng = random.Random(seed)
    people = [f"user{i}" for i in range(rng.randint(2, 10))]
    expenses = []
    for _ in range(rng.randint(1, 30)):
        amount = D(rng.randint(1, 100_000)) / 100
        sharing = rng.sample(people, rng.randint(1, len(people)))
        expenses.append(expense(rng.choice(people), amount, split_equally(amount, sharing)))

    balances = net_balances(expenses)["USD"]
    transfers = simplify_debts(balances)
    assert set(apply(balances, transfers).values()) == {D(0)}
    assert len(transfers) <= len(people) - 1
    assert all(t.amount > 0 and t.from_user_id != t.to_user_id for t in transfers)


BASE = {"amount": "10.00", "description": "Dinner"}


@pytest.mark.parametrize(
    "extra",
    [
        {"amount": "0"},
        {"amount": "-5"},
        {"amount": "1.999"},
        {"currency": "usd"},
        {"description": ""},
        {"participants": []},
        {"participants": ["ana", "ana"]},
        {"shares": [{"user_id": "ana", "amount_owed": "10.00"}]},
        {"split_type": "custom"},
        {"split_type": "custom", "shares": [{"user_id": "ana", "amount_owed": "9.99"}]},
        {"split_type": "custom", "shares": [{"user_id": "ana", "amount_owed": "5.00"}] * 2},
    ],
)
def test_bad_expenses_are_rejected(extra):
    ExpenseCreate(**BASE)
    with pytest.raises(ValidationError):
        ExpenseCreate(**BASE | extra)

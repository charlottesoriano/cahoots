"""The money maths behind expenses. Pure functions: no database, no FastAPI."""
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import NamedTuple

from models.expenses import Expense

CENT = Decimal("0.01")


class Transfer(NamedTuple):
    from_user_id: str
    to_user_id: str
    amount: Decimal


def split_equally(amount: Decimal, user_ids: list[str]) -> dict[str, Decimal]:
    """Split an amount so the shares always add up to it exactly.

    10.00 between 3 people is 3.34 + 3.33 + 3.33: the leftover cents go to the
    first people in the list.
    """
    cents = int(amount / CENT)
    base, leftover = divmod(cents, len(user_ids))
    return {
        user_id: (base + (1 if i < leftover else 0)) * CENT
        for i, user_id in enumerate(user_ids)
    }


def net_balances(expenses: Iterable[Expense]) -> dict[str, dict[str, Decimal]]:
    """currency -> {user_id -> balance}. Positive = is owed money, negative = owes."""
    balances: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for expense in expenses:
        in_currency = balances[expense.currency]
        in_currency[expense.paid_by] += expense.amount
        for share in expense.shares:
            in_currency[share.user_id] -= share.amount_owed
    return {currency: dict(users) for currency, users in balances.items()}


def simplify_debts(balances: dict[str, Decimal]) -> list[Transfer]:
    """Turn balances into a short list of payments that settles everyone.

    Greedy: the person who owes the most pays the person who is owed the most,
    until nobody owes anything. Each payment settles at least one person, so n
    people need at most n - 1 payments.
    """
    remaining = {user_id: balance for user_id, balance in balances.items() if balance != 0}
    transfers = []
    while remaining:
        # user_id breaks ties, so the same balances always give the same result
        debtor = min(remaining, key=lambda user_id: (remaining[user_id], user_id))
        creditor = min(remaining, key=lambda user_id: (-remaining[user_id], user_id))
        amount = min(-remaining[debtor], remaining[creditor])
        if amount <= 0:
            raise ValueError("balances must add up to zero")

        transfers.append(Transfer(debtor, creditor, amount))
        remaining[debtor] += amount
        remaining[creditor] -= amount
        for user_id in (debtor, creditor):
            if remaining[user_id] == 0:
                del remaining[user_id]
    return transfers

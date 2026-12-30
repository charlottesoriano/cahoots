from models.expenses import Expense, SplitType
from schemas.expenses import ExpenseCreate, ExpenseUpdate


def apply_update(expense: Expense, payload: ExpenseUpdate) -> ExpenseCreate:
    """Combine an existing expense with an edit, and check the result as a whole.

    Going back through ExpenseCreate means an edited expense follows exactly the
    same rules as a new one. Raises pydantic's ValidationError if it doesn't.
    """
    # null is treated the same as leaving the field out
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    merged = {
        "amount": expense.amount,
        "currency": expense.currency,
        "description": expense.description,
        "split_type": expense.split_type,
        "paid_by": expense.paid_by,
        **changes,
    }

    if merged["split_type"] == SplitType.equal:
        # keep the same people. biggest share first, so whoever had the leftover
        # cents keeps them and an unrelated edit doesn't change what anyone owes
        by_size = sorted(expense.shares, key=lambda share: (-share.amount_owed, share.user_id))
        merged.setdefault("participants", [share.user_id for share in by_size])
    elif expense.split_type == SplitType.custom:
        # if the amount changed too, these no longer add up and validation says so
        merged.setdefault(
            "shares",
            [{"user_id": share.user_id, "amount_owed": share.amount_owed} for share in expense.shares],
        )
    return ExpenseCreate.model_validate(merged)

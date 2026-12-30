# Phase 6 — Expenses and settlement

## Routes

Any member can add and view expenses. Only the person who added it
(`created_by`), the person who paid (`paid_by`) or an organizer can edit or delete one,
since that changes what everyone owes.

| Route                                      | What it does                            |
| ------------------------------------------ | --------------------------------------- |
| `POST /expenses/{event_id}/create`         | add an expense and its shares           |
| `GET /expenses/{event_id}`                 | list expenses with shares, newest first |
| `PATCH /expenses/{event_id}/{expense_id}`  | edit an expense                         |
| `DELETE /expenses/{event_id}/{expense_id}` | delete an expense and its shares        |
| `GET /expenses/{event_id}/settlement`      | balances and who should pay who         |

Each change also sends `{"type": "expense.created", "expense": {...}}` (or `.updated`,
`.deleted`) to everyone viewing the event (see [`../phase-5/broadcasting.md`](../phase-5/broadcasting.md)).

## Adding an expense

Equal split. Leave out `participants` to split between every member, and leave out
`paid_by` if you paid:

```json
{ "amount": "10.00", "description": "Dinner", "participants": ["user_a", "user_b"] }
```

Custom split. `shares` must add up to `amount` exactly:

```json
{
  "amount": "9.00", "description": "Taxi", "currency": "EUR", "split_type": "custom",
  "shares": [
    { "user_id": "user_a", "amount_owed": "4.00" },
    { "user_id": "user_b", "amount_owed": "5.00" }
  ]
}
```

The payer and everyone sharing the cost must be members of the event, or the request
gets a `422`. The payer doesn't have to be one of the people sharing.

## `paid_by` and `created_by`

- **`created_by`** is who entered the expense. It is always the logged-in user, can't be
  sent by the client, and never changes.
- **`paid_by`** is who fronted the money. It defaults to the logged-in user, but can be any
  member ("Paid by" in the UI), and can be edited later. Settlement only uses this one.

Expenses saved before `created_by` existed got a copy of `paid_by`, because the real
creator wasn't recorded.

## Editing an expense

Send only what changes; anything left out (or `null`) stays the same.

- **Equal split:** a new `amount` is split again between the same people. Send
  `participants` to change who shares it.
- **Custom split:** a new `amount` needs new `shares` too, or they no longer add up (`422`).
- **Switching to custom** needs `shares`. **Switching to equal** keeps the same people.

The edit is combined with the saved expense and checked by `ExpenseCreate`, so the rules
for new and edited expenses can't drift apart (`services/expenses.py`). The expense row is
locked while it's being edited (`SELECT ... FOR UPDATE`): otherwise two edits at once could
each add their own shares.

## How settlement works (`services/settlement.py`)

Three pure functions with no database, so they are easy to test:

1. `split_equally`: works in whole cents. 10.00 between 3 is 3.34 + 3.33 + 3.33; the
   leftover cents go to the first people in the list, so nothing is lost to rounding.
2. `net_balances`: paid minus owed, per person. Positive means they are owed money.
3. `simplify_debts`: the person who owes the most pays the person who is owed the most,
   and repeat until everyone is at zero.

Each payment settles at least one person, so n people need **at most n - 1 payments**.
That isn't always the fewest possible: finding the true minimum is NP-hard, and the
greedy version is what's normally used.

## Decisions

- **`Decimal`, never `float`**: floats can't store 0.1 exactly. Amounts come back as JSON
  strings (`"3.34"`) for the same reason, so don't do money maths on JS numbers.
- **One settlement per currency**: USD and EUR debts are never netted together, because
  there is no exchange rate.
- **Shares are stored, settlement is not**: someone joining later doesn't change old
  expenses, and settlement can never get out of date.

## Not built (not in the plan yet)

- Recording that someone has paid ("settle up" is a stretch goal), so balances only
  change when expenses do

## Tests

`backend/tests/test_settlement.py`, `test_expense_update.py` and
`test_expense_permissions.py`: run `uv run pytest` in `backend/`.

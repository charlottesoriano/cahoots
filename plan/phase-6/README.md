# Phase 6 — Expenses

Goal: shared-expense tracking with "who owes who" settlement. Self-contained; good demo even without realtime.

## Checklist

- [x] `POST /expenses/{event_id}/create` — add expense (amount, payer, split type)
- [x] `expense_shares` table — auto-calculated from split type (equal/custom)
- [x] `GET /expenses/{event_id}` — list expenses
- [x] `PATCH` / `DELETE /expenses/{event_id}/{expense_id}` — edit or delete (creator, payer or organizer)
- [x] `GET /expenses/{event_id}/settlement` — debt-simplification calculation ("who owes who")
- [x] Unit test the settlement algorithm separately (pure function — good portfolio artifact)

Details and decisions: [`expenses-and-settlement.md`](./expenses-and-settlement.md)

## Tables involved

`expenses` (`amount` numeric(10,2), `currency` default 'USD', `split_type` enum),
`expense_shares` (`amount_owed`). **No settlement table** — it's computed on the fly
by a service function that nets balances per event.
See [`../phase-0/database-schema.md`](../phase-0/database-schema.md).

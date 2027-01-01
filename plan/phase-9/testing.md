# Phase 9 — Tests

```bash
cd backend
uv run pytest
```

| Where              | What                                                        | Needs         |
| ------------------ | ----------------------------------------------------------- | ------------- |
| `tests/test_*.py`  | calculations, rules and error handling                      | nothing       |
| `tests/api/`       | every route, through the whole API: permissions, what gets saved, edits at the same time, the notification queue | a local Postgres |

Without `TEST_DATABASE_URL`, the tests in `tests/api/` are skipped and the rest still run.

## Running the API tests

Start a temporary Postgres with Docker:

```bash
docker run --rm -d --name cahoots-test -e POSTGRES_PASSWORD=test -p 5433:5432 postgres:17
```

Tell the tests where it is (Windows Command Prompt):

```bash
set TEST_DATABASE_URL=postgresql://postgres:test@localhost:5433/postgres
```

PowerShell uses `$env:TEST_DATABASE_URL="..."`, and macOS and Linux use `export`. Then run
`uv run pytest`. When you're done, `docker stop cahoots-test` removes the database.

**These tests delete everything in that database.** They never use `DATABASE_URL`, and they
refuse to run unless the host is `localhost`.

## On GitHub

`.github/workflows/backend-tests.yml` runs everything on each pull request, and on every
push to `dev` and `main`. It also runs `alembic check`, which fails if a model was changed
without a migration.

## Writing new ones

```python
def test_guests_cannot_invite(api, event):
    api("ben", "POST", f"/invites/{event}", status=403)
```

`event` is organized by `ana`, with `ben` and `cy` as guests. `dan` isn't in it, so he is
useful for checking that outsiders are kept out. `sql` runs a query directly. Tables are
emptied before each test.

Clerk is replaced by a test key, and Expo by a stand-in. Everything else is the real code.

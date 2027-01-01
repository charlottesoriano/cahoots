# Phase 9 — Row Level Security (RLS)

Supabase gives every table a public web API. Anyone with the project's publishable key can
call it, and that key is not a secret. Without RLS they could read and change everything,
skipping FastAPI.

RLS is now on for every table, **with no policies**. No policy means no access, so the
public API can't read or change any rows.

| Who                                         | Access                                          |
| ------------------------------------------- | ----------------------------------------------- |
| FastAPI, the worker, Alembic                | full: they connect as `postgres`, the tables' owner, and RLS doesn't limit owners |
| Supabase's public API, publishable key      | nothing                                         |
| Supabase's API with the **secret** key      | full: that key skips RLS, so it stays on the server |

## Why no policies?

Policies are needed when an app reads Supabase directly. This app only talks to FastAPI,
which already checks who is in an event (`core/permissions.py`). Writing the same rules
again in SQL would mean two places to keep in sync.

This also means RLS doesn't catch a mistake in FastAPI's own permission checks. The tests
in `tests/api/` do that.

## Adding a table

New tables start without RLS. Add this to the migration, after creating the table:

```python
op.execute('ALTER TABLE public.<table> ENABLE ROW LEVEL SECURITY')
```

`tests/api/test_row_level_security.py` fails if you forget.

## If you see it go wrong

- **Lists are suddenly empty and saving fails with "violates row-level security policy":**
  the backend isn't connected as the owner. Check the username in `DATABASE_URL`.
- **Supabase's security advisor says "RLS enabled, no policy":** that is on purpose.

Photo uploads later use Supabase Storage, which has its own rules for files.

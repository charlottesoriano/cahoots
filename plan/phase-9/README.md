# Phase 9 — Polish & portfolio-readiness

Goal: make the API presentable and safe. Do this continuously, not just at the end.

## Checklist

- [x] Input validation everywhere via Pydantic schemas (no raw dicts) — see [`input-checks.md`](./input-checks.md)
- [x] Consistent error responses (custom exception handlers) — see [`errors.md`](./errors.md)
- [x] Row Level Security in Supabase as a defense-in-depth layer — see [`row-level-security.md`](./row-level-security.md)
- [x] Pytest suite: at least auth, event CRUD, and settlement logic covered — see [`testing.md`](./testing.md)
- [x] OpenAPI docs cleaned up (`/docs` presentable — descriptions/examples)
- [x] README: architecture diagram, setup steps, `.env.example`

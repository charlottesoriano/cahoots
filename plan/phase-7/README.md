# Phase 7 — Polls

Goal: create polls, vote, live results. Reuses the realtime infra from Phase 5.

## Checklist

- [x] `POST /polls/{event_id}/create` — create poll + options
- [x] `POST /polls/{event_id}/{poll_id}/vote` — cast/change vote
- [x] `GET /polls/{event_id}/{poll_id}` — poll results (live via WebSocket broadcast on vote); `GET /polls/{event_id}` lists them
- [x] `POST /polls/{event_id}/{poll_id}/close` — close poll (organizer only)
- [ ] (Optional) Auto-apply the winning option to the event — needs new `poll_options` columns

Details and decisions: [`polls.md`](./polls.md)

## Tables involved

`polls` (`status` enum open/closed, nullable `closes_at`), `poll_options`, `poll_votes`.
One vote per user per poll is enforced in the vote route.
See [`../phase-0/database-schema.md`](../phase-0/database-schema.md).

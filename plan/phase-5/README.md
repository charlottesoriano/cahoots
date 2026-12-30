# Phase 5 — Real-time sync

Goal: live updates to connected clients. Layered on once there's something worth syncing.

## Checklist

- [x] Set up WebSocket endpoint (`/ws/events/{event_id}`) OR wire up a Supabase Realtime channel per event — see [`websocket-endpoint.md`](./websocket-endpoint.md)
- [x] Broadcast itinerary changes to connected clients — see [`broadcasting.md`](./broadcasting.md)
- [x] Broadcast presence (who's currently viewing) — in-memory connection registry (single worker)
- [x] Test with two clients connected simultaneously — `backend/tests/test_realtime.py`

## Notes

Reused later by Phase 7 (poll results broadcast on vote).

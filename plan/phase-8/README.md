# Phase 8 — Notifications

Goal: push notifications to relevant members on key events. Nice finishing touch.

## Checklist

- [x] Store Expo push tokens per user (`POST /auth/me/push-token`)
- [x] Background task/job: on new expense, new poll, itinerary change -> push to relevant members
- [x] (Optional) A real task queue instead of FastAPI `BackgroundTasks` — a Postgres queue and worker instead of Celery + Redis

Details and decisions: [`push-notifications.md`](./push-notifications.md)

## Tables involved

`users.push_token`, `notifications` (was `notification_log`).
Setting already stubbed: `EXPO_ACCESS_TOKEN` in `backend/core/config.py`.

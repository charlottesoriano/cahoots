# Phase 8 — Push notifications

**Goal:** never lose a notification, and normally send each one once.

## How it works

```
API:     save expense + its notifications  →  one transaction
Worker:  take what is due  →  send to Expo  →  mark as sent, or retry later
```

1. After login, the app saves its Expo push token with `POST /auth/me/push-token`.
2. A change and its notifications (one row per recipient) are saved in **one
   transaction**, so a crash can't save one without the other. This is called the
   *outbox pattern*.
3. The worker looks for due rows every 2 seconds and sends up to 100 at a time.
4. After 15 minutes it asks Expo for the receipt, to see if Apple or Google took it.

| File                              | Job                                       |
| --------------------------------- | ----------------------------------------- |
| `services/notifications.py`       | add notifications to the queue            |
| `services/notification_worker.py` | send, retry, check receipts               |
| `services/expo.py`                | the two HTTP calls to Expo                |
| `worker.py`                       | run the worker as its own process         |

**Adding a new notification:** call `queue_notifications(...)` *before*
`session.commit()`, with the same session as the change.

## Running the worker

| Mode                  | How                                                            | Good for               |
| --------------------- | -------------------------------------------------------------- | ---------------------- |
| Inside the API        | `RUN_WORKER_IN_API=true` (default)                             | development, free hosting |
| Its own process       | `RUN_WORKER_IN_API=false`, and run `uv run python -m worker`   | production             |

Docker Compose runs it as its own service. Running both, or several workers, is safe.
If a free host puts the API to sleep, notifications wait until it wakes up.

## Statuses

| Status      | Meaning                                                            |
| ----------- | ------------------------------------------------------------------ |
| `pending`   | not accepted by Expo yet, will be tried at `next_attempt_at`       |
| `sent`      | accepted by Expo, receipt not confirmed                            |
| `delivered` | Apple or Google has it. The phone may still be off or muted        |
| `failed`    | gave up; `last_error` says why                                     |

To see problems: `select * from notifications where status = 'failed' order by created_at desc;`

## When something goes wrong

- **Expo or the network is down:** retry after 30s, 1m, 2m, 4m ... up to once an hour,
  for 24 hours. Then `failed`.
- **The worker dies while sending:** the row was reserved for 2 minutes. After that it is
  due again.
- **The app was uninstalled** (`DeviceNotRegistered`): the token is removed. If the user
  has a newer phone, it is sent there instead.
- **One message in a batch is invalid:** the batch is split until the bad one is alone,
  so the other 99 still go out.

## Can it be sent twice?

Only if the worker dies, or the connection drops, after Expo got the message but before
that was saved. There is no way to know then, and twice is better than never. Every
message has a `collapseId` and `tag`, which should make a repeat replace the first one on
the phone. **Check this on a real device.**

`SELECT ... FOR UPDATE SKIP LOCKED` makes sure two workers never take the same row.

## What gets sent

| `type`             | When                                | Example                                  |
| ------------------ | ----------------------------------- | ---------------------------------------- |
| `new_expense`      | an expense is added                 | Ben added an expense: Dinner (USD 10.00) |
| `new_poll`         | a poll is created                   | Ana started a poll: Which weekend?       |
| `itinerary_change` | an item is added, edited or deleted | Cy added Hike to the itinerary           |

The title is the event's title. `data` has `type`, `event_id` and `item_id`, so the app
can open the right screen.

It goes to every member with a saved token, except the person who made the change.
Reordering the itinerary sends nothing, because dragging a few items would flood everyone.

**People who have the event open get it too.** The server can take a while to notice that a
phone lost its connection, so skipping "connected" people could lose notifications. The
app should decide whether to show one while it is open
(`Notifications.setNotificationHandler` in Expo).

## Push token routes

| Route                        | What it does                                                      |
| ---------------------------- | ----------------------------------------------------------------- |
| `POST /auth/me/push-token`   | save this device's token: `{ "token": "ExponentPushToken[...]" }` |
| `DELETE /auth/me/push-token` | stop notifications; call it before logging out                    |

A token belongs to a phone, not a person: saving it removes it from any other user.

## Why not Celery + Redis?

The queue has to be in Postgres anyway, to be saved together with the change. Celery would
add a broker to run and still need this table.

## Limits

- One device per user, because `users.push_token` holds one token. The latest wins.
- No muting, and no "poll closing soon" reminder.
- Old rows are never deleted. Clean them up if the table gets large.

## Setup

`EXPO_ACCESS_TOKEN` can stay empty, unless enhanced push security is turned on for the
Expo project. Don't leave a placeholder like `...` in `.env`.

## Tests

`backend/tests/test_notifications.py` uses a fake Expo. Real delivery can only be tested
once the mobile app exists.

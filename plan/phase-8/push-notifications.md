# Phase 8 — Push notifications

## How it works

1. After login, the app gets its Expo push token and saves it with
   `POST /auth/me/push-token`.
2. Someone adds an expense, starts a poll or changes the itinerary.
3. After the response is sent, a FastAPI `BackgroundTasks` job
   (`services/notifications.py`) finds the other members' tokens and sends one request
   per 100 messages to Expo, which delivers them to iOS and Android.

## Routes

| Route                        | What it does                                        |
| ---------------------------- | --------------------------------------------------- |
| `POST /auth/me/push-token`   | save this device's token: `{ "token": "ExponentPushToken[...]" }` |
| `DELETE /auth/me/push-token` | stop notifications; call it before logging out      |

Both return `204` with no body.

## What gets sent

| `type`             | When                                | Example                                    |
| ------------------ | ----------------------------------- | ------------------------------------------ |
| `new_expense`      | an expense is added                 | Ben added an expense: Dinner (USD 10.00)   |
| `new_poll`         | a poll is created                   | Ana started a poll: Which weekend?         |
| `itinerary_change` | an item is added, edited or deleted | Cy added Hike to the itinerary             |

The title is the event's title. `data` has `type`, `event_id` and `item_id` (the expense,
poll or itinerary item), so the app can open the right screen when it's tapped.

## Who gets it

Every member with a saved token, except:

- the person who made the change
- anyone with the event open, because they already see it live over the WebSocket

## Decisions

- **`BackgroundTasks`, not Celery.** No extra worker or Redis to run. The trade-off: if
  the server stops at the wrong moment, that notification is lost.
- **A failed notification never affects the change.** The change is already saved, so
  errors are only logged.
- **Reordering doesn't notify.** Dragging a few items would flood everyone.
- **A token belongs to a phone, not a person.** Saving a token removes it from any other
  user, so someone who logged out doesn't keep getting notifications there.
- **Dead tokens are removed.** Expo answers `DeviceNotRegistered` once the app is
  uninstalled, and the token is cleared.
- **`notification_log`** gets a row for each message Expo accepted. Accepted doesn't
  guarantee it was shown on the phone.

## Limits

- One device per user, because `users.push_token` holds one token. The latest device wins.
- No receipts: Expo can report delivery problems later, but nothing checks for them.
- No way to mute an event or a type of notification.
- No "poll closing soon" reminder, which would need a scheduler.

## Setup

`EXPO_ACCESS_TOKEN` can stay empty, unless enhanced push security is turned on for the
Expo project. Don't leave a placeholder like `...` in `.env`: Expo would reject it.

## Tests

`backend/tests/test_notifications.py` uses a fake Expo. Real delivery can only be tested
once the mobile app exists and can get a token.

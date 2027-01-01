# Phase 5 · Items 2–4 — Broadcasting, presence and tests

Builds on [`websocket-endpoint.md`](./websocket-endpoint.md).

## How it fits together

- **`core/realtime.py`** holds one shared `manager`. It keeps `rooms`: which sockets
  are connected to which event, and which user is behind each socket.
- **`routers/websockets.py`** registers a socket after auth passes and removes it in
  `finally`, so it leaves the room however the connection ends.
- **`routers/itinerary.py`** calls `broadcast_change(...)` after each commit.

Clients only listen. Changes still go through the HTTP routes, and anything a client
sends after the auth message is ignored.

## Messages the client receives

| `type`                | Other field | When                                              |
| --------------------- | ----------- | ------------------------------------------------- |
| `presence`            | `users`     | someone joins or leaves (also sent to the joiner) |
| `itinerary.created`   | `items`     | an item was added                                 |
| `itinerary.updated`   | `items`     | an item was edited                                |
| `itinerary.reordered` | `items`     | items got a new `sort_order`                      |
| `itinerary.deleted`   | `items`     | an item was removed                               |
| `expense.created`     | `expense`   | an expense was added (Phase 6)                    |
| `expense.updated`     | `expense`   | an expense was edited                             |
| `expense.deleted`     | `expense`   | an expense was removed                            |
| `poll.created`        | `poll`      | a poll was created (Phase 7)                      |
| `poll.voted`          | `poll`      | someone voted or changed their vote               |
| `poll.closed`         | `poll`      | an organizer closed a poll                        |

- `items` is always a list of `ItineraryRead`, even for one item. `reordered` only
  has the items that were in the request, not the whole itinerary.
- `users` is the full list of current viewers (`id`, `display_name`, `avatar_url`), so
  the client replaces its list. Someone on two devices is listed once.
- The person who made the change gets the broadcast too, so match items by `id`
  instead of always appending.
- Missed messages are not replayed. After reconnecting, fetch the itinerary again.

## Decisions

- **Broadcast after `commit()`**: otherwise clients could hear about a change that
  then fails to save.
- **`BackgroundTasks`**: the broadcast runs after the response is sent, so a slow
  viewer never slows down the person editing.
- **`asyncio.gather` + a 5s timeout per send**: one slow or dead socket doesn't hold up
  the others. A socket that fails is closed and removed, so the client can reconnect.
- **`model_dump(mode="json")`**: `send_json` can't handle UUIDs or datetimes.
- **In-memory, not Redis**: enough for a single uvicorn worker. More than one worker
  needs Redis pub/sub, because each worker would only know its own sockets.

## Known limit

Membership is only checked when connecting. There is no "remove member" route yet; when
one is added, it should also close that person's sockets.

## Tests

`backend/tests/test_realtime.py` connects two clients at once. The database and Clerk are
faked, so no `.env` is needed:

```bash
cd backend
uv run pytest
```

To try it by hand, open two Postman WebSocket tabs on the same event, authenticate both,
then edit the itinerary from `/docs`.

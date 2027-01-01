# Phase 7 — Polls

## Routes

| Route                                     | Who       | What it does                       |
| ----------------------------------------- | --------- | ---------------------------------- |
| `POST /polls/{event_id}/create`           | organizer | create a poll with 2–20 options    |
| `GET /polls/{event_id}`                   | member    | list polls with results, newest first |
| `GET /polls/{event_id}/{poll_id}`         | member    | one poll with results              |
| `POST /polls/{event_id}/{poll_id}/vote`   | member    | vote, or change your vote          |
| `POST /polls/{event_id}/{poll_id}/close`  | organizer | stop voting                        |

Create:

```json
{ "question": "Which weekend?", "options": ["Sept 12-14", "Sept 19-21"], "closes_at": "2027-08-01T18:00:00+08:00" }
```

`closes_at` is optional, must be in the future, and needs a timezone. Vote with
`{ "option_id": "..." }`.

## Results

Every route returns the whole poll with its results. Each option has `votes` and
`voter_ids`; a client finds its own vote by looking for its user id there. **Votes are
not anonymous.**

`leading_option_ids` has the option(s) with the most votes. More than one means a tie, and
an empty list means nobody has voted. Once the poll is closed, it is the result.

Everyone viewing the event also receives `poll.created`, `poll.voted` and `poll.closed`,
each with the full `poll`, so the client can replace its copy
(see [`../phase-5/broadcasting.md`](../phase-5/broadcasting.md)).

## Decisions

- **One vote per person per poll.** The database only blocks voting twice for the same
  *option*, so the route moves your existing vote. The poll row is locked meanwhile
  (`SELECT ... FOR UPDATE`), so a double tap can't add two votes.
- **`closes_at` is checked when it matters.** No job flips `status` when the time passes.
  `is_open()` checks both, and responses show `closed` once the time is up. Use
  `is_open()` rather than `poll.status` in new code.
- **`uuid7` ids for options.** They increase over time, so sorting by id keeps the order
  the options were written in, without a position column.
- **`409` when voting on a closed poll.** The request is valid, but the poll's state
  doesn't allow it.

## Not built

- **Applying the winner to the event** (optional in the plan). Options are only text, so
  the app can't tell which dates "Sept 12-14" means. It would need optional `start_date`,
  `end_date` and `location` columns on `poll_options`. For now, the organizer updates the
  event with `PUT /events/{event_id}`.
- Editing or deleting a poll, and withdrawing a vote.
- A `poll.closed` message when `closes_at` passes by itself. The client already has
  `closes_at` and can show the poll as closed.

## Tests

`backend/tests/test_polls.py`: run `uv run pytest` in `backend/`.

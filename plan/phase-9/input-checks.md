# Phase 9 — Input checks

Invalid input gets a `422` that names the field, see [`errors.md`](./errors.md).

| What              | Rule                                                                       |
| ----------------- | -------------------------------------------------------------------------- |
| Event             | `title`, `start_date` and `end_date` are required, and can't be set to null |
| Event dates       | the end can't be before the start. One-day events are fine                 |
| Itinerary item    | `title`, `day_index` and `sort_order` are required                         |
| `day_index`       | 0 or more: the first day is 0                                              |
| Coordinates       | optional. Latitude -90 to 90, longitude -180 to 180, always both together  |
| Itinerary times   | optional. They need a timezone, and the end can't be before the start      |
| Titles, expense descriptions, polls | can't be blank, up to 200 characters. Spaces around the text are removed |
| Other text        | up to 5,000 characters                                                     |
| Reordering        | up to 500 items at once                                                    |
| Any request       | up to 1 MB (`core/limits.py`)                                              |

## Editing

An edit may send only one of two related fields, like a new `start_date`. `check_edit`
(`schemas/validators.py`) combines it with what is saved before checking. The row is locked
while this happens, so two edits at the same time can't add up to something invalid.

## Events from before this rule

The date columns still allow null in the database, so older events without dates keep
working. Changing one date on such an event requires the other one too.

## Things people could send on purpose

`tests/api/test_attacks.py` sends forged tokens, huge requests, impossible dates and
characters that Postgres can't save. None of them may cause a `500`. Add to it when you add
a route that takes a new kind of input.

## Logs

Queries contain emails, push tokens and invite links, so they are only logged with
`DEBUG=true` in `.env`. Keep it off once the API is online.

## Known limits

- There is no limit on how many requests someone can make. Add one before the API is
  public, usually at the host.
- A live connection stays open after the login token expires, until the app disconnects.

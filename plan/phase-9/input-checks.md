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
| Titles, expense descriptions, polls | can't be blank. Spaces around the text are removed       |

## Editing

An edit may send only one of two related fields, like a new `start_date`. `check_edit`
(`schemas/validators.py`) combines it with what is saved before checking. The row is locked
while this happens, so two edits at the same time can't add up to something invalid.

## Events from before this rule

The date columns still allow null in the database, so older events without dates keep
working. Changing one date on such an event requires the other one too.

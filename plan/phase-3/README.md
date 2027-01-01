# Phase 3 — Itinerary

Goal: the first "real" feature — day-by-day itinerary items, ordered.

## Checklist

- [x] `POST /itinerary/{event_id}/create` — add itinerary item
- [x] `GET /itinerary/{event_id}` — list items (ordered by `day_index`, then `sort_order`)
- [x] `PATCH /itinerary/{event_id}/{itinerary_id}` — edit item
- [x] `PATCH /itinerary/{event_id}/reorder` — bulk reorder (accepts a list of `itinerary_id` + `sort_order`)
- [x] `DELETE /itinerary/{event_id}/{itinerary_id}`

## Tables involved

`itinerary_items` (`day_index`, `sort_order`, optional `latitude`/`longitude` for map view),
`itinerary_comments` (optional). See `[../phase-0/database-schema.md](../phase-0/database-schema.md)`.
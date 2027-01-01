"""The text shown at the top of /docs. The routes describe themselves, in their docstrings."""

DESCRIPTION = """
Plan an event together: a shared itinerary, split expenses, polls and live updates.

### Logging in

Every route needs a Clerk session token, except the health checks and the Clerk webhook.
Click **Authorize** and paste the token, without `Bearer`. Clerk's tokens only last about
a minute, so a sudden `401` usually means you need a new one.

### Who can do what

Everyone in an event is a **guest** or an **organizer**. Whoever creates the event is its
organizer, and people who join with an invite are guests. People outside the event get a
`403`.

### Errors

Every error has the same shape. Check `code` in the app and show `message` to people.
`fields` lists what to fix when the input is invalid.

```json
{ "error": { "code": "not_found", "message": "Event not found", "fields": [] } }
```

### Editing

Only the fields you send are changed.

### Live updates

Connect to `/api/v1/ws/events/{event_id}`, which can't be listed below because it is a
WebSocket. Send this within 5 seconds:

```json
{ "type": "auth", "token": "<session token>" }
```

After that, only listen. Changes are still made with the routes below. Each message has a
`type`:

| `type`                                                      | Also contains |
| ----------------------------------------------------------- | ------------- |
| `presence`                                                  | `users`: who has the event open |
| `itinerary.created`, `.updated`, `.reordered`, `.deleted`   | `items`       |
| `expense.created`, `.updated`, `.deleted`                   | `expense`     |
| `poll.created`, `.voted`, `.closed`                         | `poll`        |

If the login fails or you aren't in the event, the connection closes with code `1008`.
"""

# in the order they appear on the page
TAGS = [
    {"name": "auth", "description": "The logged-in user, and this phone's notifications."},
    {"name": "events", "description": "The trip or event everything else belongs to."},
    {"name": "invites", "description": "Links that let people join an event."},
    {"name": "itinerary", "description": "The plan, day by day."},
    {"name": "expenses", "description": "Who paid, who owes, and how to settle up. Amounts are strings, like `\"10.00\"`, so no cents get lost."},
    {"name": "polls", "description": "Decide together. Each person has one vote per poll."},
    {"name": "webhooks", "description": "Called by other services, not by the app."},
    {"name": "health", "description": "For hosts and monitoring."},
]

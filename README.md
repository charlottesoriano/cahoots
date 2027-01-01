# Cahoots

Cahoots is a collaborative event/trip planner — shared itineraries, expense
splitting, polls, and live sync for a group planning something together.

This is a small personal learning project. I'm using it to pick up two
stacks I hadn't worked with professionally before: **Python/FastAPI** on the
backend and **React Native (Expo)** on the frontend. The goal is hands-on
practice, not production polish — expect the scope and structure to evolve
as I learn.

## What works today

The backend is nearly finished. The app hasn't been started yet.

- **Events and invites:** organizers and guests, with invite links that last 24 hours
- **Itinerary:** planned day by day, with reordering
- **Expenses:** equal or custom splits, several currencies, and a short list of payments to settle up
- **Polls:** one vote per person, with an optional closing time
- **Live updates:** everyone viewing an event sees changes and who else is there
- **Push notifications:** saved together with the change, so a crash can't lose them

## Architecture

```mermaid
flowchart LR
    app["Mobile app<br/>(Expo, planned)"]
    clerk["Clerk<br/>(login)"]
    expo["Expo Push<br/>(Apple and Google)"]

    subgraph backend["backend/"]
        api["FastAPI<br/>REST + WebSocket"]
        worker["Notification worker"]
    end

    db[("Postgres<br/>(Supabase)")]

    app -- "logs in" --> clerk
    app <-- "requests and live updates" --> api
    clerk -- "webhook: new user" --> api
    api -- "changes + notifications<br/>in one transaction" --> db
    db -- "notifications to send" --> worker
    worker --> expo
    expo -. "push" .-> app
```

- **Login:** the app gets a token from Clerk, and the API checks its signature on every request.
- **Live updates:** these are kept in memory, so the API has to run as a single process for now.
- **Notifications:** the worker runs inside the API by default, or as its own process.
  See [how it works](plan/phase-8/push-notifications.md).

## Stack

- **Backend**: Python, FastAPI, SQLModel, Alembic, Supabase (Postgres), Clerk (login)
- **Frontend** (planned): React Native with Expo
- See [plan/stack.md](plan/stack.md) for the full intended stack and
  [plan/functionalities.md](plan/functionalities.md) for the feature list.

## Project structure

```
backend/
  routers/      the routes
  services/     the logic behind them, and the notification worker
  models/       database tables
  schemas/      what requests and responses look like
  core/         settings, login, permissions, errors
  migrations/   database changes (Alembic)
  tests/
plan/           design notes, phases and checklists
```

## Backend setup

You need [uv](https://docs.astral.sh/uv/), which also installs Python, and free
[Supabase](https://supabase.com) and [Clerk](https://clerk.com) accounts.

**1. Install the packages**

```bash
cd backend
uv sync
```

**2. Create your `.env`**

```bash
cp .env.example .env
```

On Windows Command Prompt, use `copy` instead of `cp`. These have to be filled in:

| Setting                        | Where to find it                                                      |
| ------------------------------ | --------------------------------------------------------------------- |
| `DATABASE_URL`                 | Supabase → Connect. It has to start with `postgresql://`              |
| `CLERK_ISSUER`                 | Clerk → API Keys → Frontend API URL                                   |
| `CLERK_JWKS_URL`               | the same URL, followed by `/.well-known/jwks.json`                    |
| `CLERK_WEBHOOK_SIGNING_SECRET` | Clerk → Webhooks → your endpoint (step 3)                             |

The comments in `.env.example` explain the rest.

**3. Connect Clerk**

People are added to the database when Clerk reports a signup, and Clerk can't reach
`localhost`. Start a tunnel, for example with [ngrok](https://ngrok.com):

```bash
ngrok http 8000
```

In Clerk, add a webhook for the `user.created` event with the address below, then copy its
signing secret to `.env`. The API doesn't start without it.

```
https://<your-tunnel>/api/v1/webhooks/clerk
```

The details are in [plan/phase-1/route-protection.md](plan/phase-1/route-protection.md).

**4. Create the tables and start the API**

```bash
uv run alembic upgrade head
```

```bash
uv run uvicorn main:app --reload
```

Open `http://localhost:8000/health`. It shows `{"status":"ok"}` when the database works.

Sign up through Clerk after this, so the webhook can add you to the database.

### API docs

Every route is described at `http://localhost:8000/docs`, where you can also try them.
Error codes are listed in [plan/phase-9/errors.md](plan/phase-9/errors.md).

### Running with Docker

Runs the API and the notification worker. It needs the same `.env`.

```bash
cd backend
docker compose up
```

### Tests

```bash
cd backend
uv run pytest
```

This skips the tests that need a database. [plan/phase-9/testing.md](plan/phase-9/testing.md)
explains how to run those too. GitHub runs all of them on every pull request.

## Progress

This project is being built in phases. See [plan/](plan/) for the details, and
[plan/backend-functionalities.md](plan/backend-functionalities.md) for the checklist.

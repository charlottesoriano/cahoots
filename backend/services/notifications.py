"""Push notifications through Expo's push service."""
import logging
import uuid

import httpx
from sqlmodel import select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from core.config import settings
from core.realtime import manager
from database.database import engine
from models import Event, EventMember, NotificationLog, User

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
MAX_PER_REQUEST = 100  # Expo's limit
MAX_BODY_LENGTH = 180  # phones cut long text off anyway


def new_client() -> httpx.AsyncClient:
    # the access token is optional: Expo only needs it if you turned on enhanced
    # push security for the project
    headers = {"Authorization": f"Bearer {settings.EXPO_ACCESS_TOKEN}"} if settings.EXPO_ACCESS_TOKEN else {}
    return httpx.AsyncClient(headers=headers, timeout=10)


async def send_push(messages: list[dict]) -> list[dict]:
    """Send messages and return one ticket per message, in the same order.

    A ticket is {"status": "ok", ...} or {"status": "error", "details": {"error": ...}}.
    """
    tickets = []
    async with new_client() as client:
        for start in range(0, len(messages), MAX_PER_REQUEST):
            batch = messages[start : start + MAX_PER_REQUEST]
            try:
                response = await client.post(EXPO_PUSH_URL, json=batch)
                response.raise_for_status()
                result = response.json()["data"]
                if len(result) != len(batch):
                    raise ValueError(f"expected {len(batch)} tickets, got {len(result)}")
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
                # one failed batch shouldn't stop the others
                logger.warning("Expo push request failed: %s", error)
                result = [{"status": "error"}] * len(batch)
            tickets.extend(result)
    return tickets


async def notify_event_members(
    event_id: uuid.UUID, actor_id: str, type: str, text: str, item_id: uuid.UUID
) -> None:
    """Tell the other members what someone did. Run this as a background task.

    `text` continues the person's name: "added an expense: Dinner".
    """
    try:
        await _notify_event_members(event_id, actor_id, type, text, item_id)
    except Exception:
        # the change itself is already saved, so a failed notification is only logged
        logger.exception("Could not send %s notifications for event %s", type, event_id)


async def _notify_event_members(event_id, actor_id, type, text, item_id) -> None:
    # skip the person who did it, and anyone with the event open: they see it live
    skip = {actor_id, *(viewer["id"] for viewer in manager.viewers(event_id))}

    # a background task runs after the request, so it needs its own session. it is
    # closed before talking to Expo, so a slow reply doesn't hold a connection
    async with AsyncSession(engine) as session:
        event = await session.get(Event, event_id)
        actor = await session.get(User, actor_id)
        if event is None or actor is None:
            return
        title, name = event.title, actor.display_name
        recipients = (await session.exec(
            select(User.id, User.push_token)
            .join(EventMember, EventMember.user_id == User.id)
            .where(EventMember.event_id == event_id, User.push_token.is_not(None), User.id.not_in(skip))
        )).all()
    if not recipients:
        return

    body = f"{name} {text}"
    if len(body) > MAX_BODY_LENGTH:
        body = body[: MAX_BODY_LENGTH - 1] + "…"
    # the app reads `data` when the notification is tapped, to open the right screen
    data = {"type": type, "event_id": str(event_id), "item_id": str(item_id)}
    tickets = await send_push([
        {"to": token, "title": title, "body": body, "sound": "default", "data": data} for _, token in recipients
    ])

    async with AsyncSession(engine) as session:
        for (user_id, token), ticket in zip(recipients, tickets):
            if ticket.get("status") == "ok":
                session.add(NotificationLog(user_id=user_id, event_id=event_id, type=type))
                continue
            error = (ticket.get("details") or {}).get("error")
            logger.warning("Expo rejected a %s notification for user %s: %s", type, user_id, error)
            if error == "DeviceNotRegistered":
                # the app was uninstalled, so stop using this token. checking the token
                # too avoids wiping a new one saved in the meantime
                await session.exec(
                    update(User).where(User.id == user_id, User.push_token == token).values(push_token=None)
                )
        await session.commit()

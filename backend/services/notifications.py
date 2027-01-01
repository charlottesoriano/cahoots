"""Queue push notifications. Sending them is the worker's job (notification_worker.py)."""
import uuid
from datetime import datetime, timezone

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from models import Event, EventMember, Notification, User

MAX_BODY_LENGTH = 180  # phones cut long text off anyway


async def queue_notifications(
    session: AsyncSession, event_id: uuid.UUID, actor_id: str, type: str, text: str, item_id: uuid.UUID
) -> None:
    """Tell the other members what someone did.

    Call this BEFORE session.commit(), with the same session as the change itself. Then
    both are saved or neither is, and a crash can't lose the notification in between.

    `text` continues the person's name: "added an expense: Dinner".
    """
    title, name = (await session.exec(
        select(Event.title, User.display_name).where(Event.id == event_id, User.id == actor_id)
    )).one()
    recipients = (await session.exec(
        select(User.id)
        .join(EventMember, EventMember.user_id == User.id)
        .where(EventMember.event_id == event_id, User.id != actor_id, User.push_token.is_not(None))
    )).all()

    body = f"{name} {text}"
    if len(body) > MAX_BODY_LENGTH:
        body = body[: MAX_BODY_LENGTH - 1] + "…"
    now = datetime.now(timezone.utc)
    session.add_all(
        Notification(
            user_id=user_id,
            event_id=event_id,
            type=type,
            title=title,
            body=body,
            # the app reads this when the notification is tapped
            data={"type": type, "event_id": str(event_id), "item_id": str(item_id)},
            next_attempt_at=now,
        )
        for user_id in recipients
    )

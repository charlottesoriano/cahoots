import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, DateTime, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB

if TYPE_CHECKING:
    from models.users import User
    from models.events import Event


class NotificationStatus(str, Enum):
    pending = "pending"  # not accepted by Expo yet
    sent = "sent"  # accepted by Expo, delivery not confirmed yet
    delivered = "delivered"  # Apple or Google has it (the phone may still be off)
    failed = "failed"  # gave up, see last_error


class Notification(SQLModel, table=True):
    """One push notification to one person.

    Saved in the same transaction as the change it is about, then sent by the worker
    (services/notification_worker.py). Finished rows stay as a log.
    """

    __tablename__ = "notifications"
    # the worker looks for due rows every few seconds. finished rows have no
    # next_attempt_at, so they are left out of this index and it stays small
    __table_args__ = (
        Index(
            "ix_notifications_due",
            "next_attempt_at",
            postgresql_where=text("next_attempt_at IS NOT NULL"),
        ),
    )

    # uuid, PK
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)

    # text, FK → users.id — the recipient
    user_id: str = Field(foreign_key="users.id", index=True)

    # uuid, FK → events.id, nullable — not every notification is event-scoped
    event_id: uuid.UUID | None = Field(
        default=None, foreign_key="events.id", index=True, ondelete="CASCADE"
    )

    # text — 'new_expense', 'new_poll' or 'itinerary_change'
    type: str

    # what the phone shows
    title: str
    body: str

    # jsonb — what the app needs to open the right screen
    data: dict = Field(sa_column=Column(JSONB, nullable=False))

    # enum('pending','sent','delivered','failed')
    status: NotificationStatus = Field(default=NotificationStatus.pending)

    # int — how many times sending was tried
    attempts: int = Field(default=0)

    # timestamptz, nullable — when the worker should look at this again. null = finished
    next_attempt_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )

    # text, nullable — why the last try didn't work
    last_error: str | None = Field(default=None)

    # text, nullable — the token it was sent to, and Expo's id to ask for the receipt
    push_token: str | None = Field(default=None)
    ticket_id: str | None = Field(default=None)

    # timestamptz, default now()
    created_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    )

    # timestamptz, nullable — when Expo accepted it
    sent_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )

    # --- connections ---
    user: "User" = Relationship(back_populates="notifications")
    event: Optional["Event"] = Relationship(back_populates="notifications")

"""Sends queued notifications, retries failures and checks Expo's receipts.

Runs inside the API (RUN_WORKER_IN_API=true) or on its own (`python -m worker`). Running
several at once is safe: SKIP LOCKED makes sure each row is only taken by one of them.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from database.database import worker_engine
from models import Notification, NotificationStatus, User
from services.expo import MAX_PER_REQUEST, get_receipts, send_push

logger = logging.getLogger(__name__)

POLL_SECONDS = 2
# how long a row is reserved for the worker that took it. if that worker dies, the row
# becomes due again after this
LEASE = timedelta(minutes=2)
GIVE_UP_AFTER = timedelta(hours=24)
FIRST_RETRY = timedelta(seconds=30)
LONGEST_RETRY = timedelta(hours=1)
# Expo needs some time before it knows whether Apple or Google took the message
RECEIPT_DELAY = timedelta(minutes=15)

# trying again can't fix these. everything else is retried
PERMANENT_ERRORS = {"DeviceNotRegistered", "MessageTooBig"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def retry_delay(attempts: int) -> timedelta:
    """30s, 1m, 2m, 4m ... up to once an hour."""
    return min(FIRST_RETRY * 2 ** min(attempts - 1, 20), LONGEST_RETRY)


def finish(notification: Notification, status: NotificationStatus, error: str | None = None) -> None:
    notification.status = status
    notification.last_error = error
    notification.next_attempt_at = None


def handle_failure(notification: Notification, user: User, result: dict) -> None:
    """Decide what happens after Expo's ticket or receipt says it didn't work."""
    code = (result.get("details") or {}).get("error")
    reason = code or result.get("message") or "unknown error"
    now = utcnow()

    has_newer_device = False
    if code == "DeviceNotRegistered":
        # the app was uninstalled, so stop using this token. if the user has logged in
        # on another phone since, try again with that one
        if user.push_token == notification.push_token:
            user.push_token = None
        has_newer_device = user.push_token is not None

    next_try = now + retry_delay(notification.attempts)
    if (code in PERMANENT_ERRORS and not has_newer_device) or next_try > notification.created_at + GIVE_UP_AFTER:
        logger.warning("Giving up on notification %s: %s", notification.id, reason)
        finish(notification, NotificationStatus.failed, reason)
    else:
        notification.status = NotificationStatus.pending
        notification.last_error = reason
        notification.ticket_id = None
        notification.next_attempt_at = next_try


def handle_ticket(notification: Notification, user: User, ticket: dict) -> None:
    if ticket.get("status") != "ok":
        handle_failure(notification, user, ticket)
        return
    now = utcnow()
    notification.status = NotificationStatus.sent
    notification.sent_at = now
    notification.last_error = None
    notification.ticket_id = ticket.get("id")
    notification.next_attempt_at = now + RECEIPT_DELAY if notification.ticket_id else None


def handle_receipt(notification: Notification, user: User, receipt: dict | None) -> None:
    now = utcnow()
    if receipt is None:
        # not ready: ask again later. Expo only keeps receipts for about a day
        too_late = notification.sent_at is None or now + RECEIPT_DELAY > notification.sent_at + GIVE_UP_AFTER
        notification.next_attempt_at = None if too_late else now + RECEIPT_DELAY
    elif receipt.get("status") == "ok":
        finish(notification, NotificationStatus.delivered)
    else:
        handle_failure(notification, user, receipt)


async def claim_due() -> list[Notification]:
    """Reserve up to 100 due rows for this worker."""
    now = utcnow()
    # expire_on_commit=False keeps the rows readable after the session is closed
    async with AsyncSession(worker_engine, expire_on_commit=False) as session:
        rows = (await session.exec(
            select(Notification)
            .where(Notification.next_attempt_at <= now)
            .order_by(Notification.next_attempt_at)
            .limit(MAX_PER_REQUEST)
            .with_for_update(skip_locked=True)
        )).all()
        claimed = []
        for row in rows:
            if row.status == NotificationStatus.pending:
                user = await session.get(User, row.user_id)
                if row.created_at + GIVE_UP_AFTER <= now:
                    finish(row, NotificationStatus.failed, row.last_error or "too old to send")
                    continue
                if user.push_token is None:
                    finish(row, NotificationStatus.failed, "no device")
                    continue
                row.push_token = user.push_token
                row.attempts += 1
            row.next_attempt_at = now + LEASE
            claimed.append(row)
        await session.commit()
        return claimed


async def process_due() -> int:
    """Handle one batch. Returns how many rows were handled."""
    claimed = await claim_due()
    to_send = [row for row in claimed if row.status == NotificationStatus.pending]
    to_check = [row for row in claimed if row.status == NotificationStatus.sent]
    if not claimed:
        return 0

    # no database session is open while waiting for Expo
    results = {}
    if to_send:
        tickets = await send_push([
            {
                "to": row.push_token,
                "title": row.title,
                "body": row.body,
                "data": row.data,
                "sound": "default",
                # if this ever gets sent twice, the second replaces the first on the phone
                "collapseId": str(row.id),
                "tag": str(row.id),
            }
            for row in to_send
        ])
        results = {row.id: (handle_ticket, ticket) for row, ticket in zip(to_send, tickets)}
    if to_check:
        receipts = await get_receipts([row.ticket_id for row in to_check])
        results |= {row.id: (handle_receipt, receipts.get(row.ticket_id)) for row in to_check}

    async with AsyncSession(worker_engine) as session:
        for notification_id, (handle, result) in results.items():
            notification = await session.get(Notification, notification_id)
            if notification is not None:  # None = the event was deleted meanwhile
                handle(notification, await session.get(User, notification.user_id), result)
        await session.commit()
    return len(claimed)


async def run_worker(stop: asyncio.Event) -> None:
    """Keep going until `stop` is set. Finishes the current batch first, so a normal
    restart doesn't cause duplicates."""
    logger.info("Notification worker started")
    while not stop.is_set():
        try:
            handled = await process_due()
        except Exception:
            # e.g. the database is unreachable. the rows are still there, so keep trying
            logger.exception("Notification worker failed, trying again")
            handled = 0
        if handled < MAX_PER_REQUEST:  # otherwise there may be more waiting
            try:
                await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
            except TimeoutError:
                pass
    logger.info("Notification worker stopped")

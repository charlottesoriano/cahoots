"""The two calls Cahoots makes to Expo's push service."""
import logging

import httpx

from core.config import settings

logger = logging.getLogger(__name__)

SEND_URL = "https://exp.host/--/api/v2/push/send"
RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
MAX_PER_REQUEST = 100  # Expo's limit for sending


def new_client() -> httpx.AsyncClient:
    # the access token is optional: Expo only needs it if you turned on enhanced
    # push security for the project
    headers = {"Authorization": f"Bearer {settings.EXPO_ACCESS_TOKEN}"} if settings.EXPO_ACCESS_TOKEN else {}
    return httpx.AsyncClient(headers=headers, timeout=10)


async def send_push(messages: list[dict]) -> list[dict]:
    """Send up to 100 messages and return one ticket per message, in the same order.

    A ticket is {"status": "ok", "id": ...} or {"status": "error", "message": ...,
    "details": {"error": ...}}. If the request itself fails, every message gets an
    error ticket without details.
    """
    async with new_client() as client:
        return await _send(client, messages)


async def _send(client: httpx.AsyncClient, messages: list[dict]) -> list[dict]:
    try:
        response = await client.post(SEND_URL, json=messages)
        # Expo refused the request as a whole. one bad message must not take the other
        # 99 down with it, so split the batch until the bad one is on its own.
        # (401/403 is our access token and 429 is "slow down": splitting won't help)
        if 400 <= response.status_code < 500 and response.status_code not in (401, 403, 429) and len(messages) > 1:
            middle = len(messages) // 2
            return await _send(client, messages[:middle]) + await _send(client, messages[middle:])
        response.raise_for_status()
        tickets = response.json()["data"]
        if len(tickets) != len(messages):
            raise ValueError(f"expected {len(messages)} tickets, got {len(tickets)}")
        return tickets
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        logger.warning("Expo push request failed: %r", error)
        return [{"status": "error", "message": repr(error)}] * len(messages)


async def get_receipts(ticket_ids: list[str]) -> dict[str, dict]:
    """ticket id -> receipt. Receipts that aren't ready yet are left out."""
    async with new_client() as client:
        try:
            response = await client.post(RECEIPTS_URL, json={"ids": ticket_ids})
            response.raise_for_status()
            return dict(response.json()["data"])
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            logger.warning("Expo receipts request failed: %r", error)
            return {}

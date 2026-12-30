import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from core.config import settings
from schemas.users import PushTokenCreate
from services import notifications

OK = {"status": "ok", "id": "ticket"}


@pytest.fixture
def expo(monkeypatch):
    """A stand-in for Expo. Returns the requests it got; set .reply to change its answer."""

    class Expo:
        requests: list[httpx.Request] = []

        def reply(self, request):
            return httpx.Response(200, json={"data": [OK] * len(json.loads(request.content))})

    fake = Expo()
    fake.requests = []

    def handle(request):
        fake.requests.append(request)
        return fake.reply(request)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        notifications.httpx, "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    return fake


def send(count):
    return asyncio.run(notifications.send_push([{"to": str(n)} for n in range(count)]))


def test_large_groups_are_sent_in_batches_of_100(expo):
    assert send(250) == [OK] * 250
    batches = [json.loads(request.content) for request in expo.requests]
    assert [len(batch) for batch in batches] == [100, 100, 50]
    assert [m["to"] for batch in batches for m in batch] == [str(n) for n in range(250)]


@pytest.mark.parametrize(
    "bad_reply",
    [
        httpx.Response(500, text="oops"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"errors": [{"code": "FAILED"}]}),
        httpx.Response(200, json={"data": [OK]}),  # fewer tickets than messages
    ],
)
def test_a_failed_batch_does_not_stop_the_others(expo, bad_reply):
    good = expo.reply
    expo.reply = lambda request: bad_reply if len(expo.requests) == 1 else good(request)
    assert [ticket["status"] for ticket in send(150)] == ["error"] * 100 + ["ok"] * 50


def test_no_connection_is_reported_as_errors(expo):
    def fail(request):
        raise httpx.ConnectError("offline")

    expo.reply = fail
    assert send(1) == [{"status": "error"}]


@pytest.mark.parametrize("token, header", [("", None), ("secret", "Bearer secret")])
def test_access_token_is_only_sent_when_set(expo, monkeypatch, token, header):
    monkeypatch.setattr(settings, "EXPO_ACCESS_TOKEN", token)
    send(1)
    assert expo.requests[0].headers.get("Authorization") == header


def test_errors_never_escape_the_background_task(monkeypatch):
    async def explode(*args):
        raise RuntimeError("database is down")

    monkeypatch.setattr(notifications, "_notify_event_members", explode)
    asyncio.run(notifications.notify_event_members(None, "ana", "new_poll", "started a poll", None))


@pytest.mark.parametrize("token", ["ExponentPushToken[abc-123_X]", "ExpoPushToken[abc]"])
def test_expo_tokens_are_accepted(token):
    assert PushTokenCreate(token=token).token == token


@pytest.mark.parametrize("token", ["", "abc", "ExponentPushToken[]", "ExponentPushToken[a b]", "xExpoPushToken[a]", "ExpoPushToken[a]\n"])
def test_other_tokens_are_rejected(token):
    with pytest.raises(ValidationError):
        PushTokenCreate(token=token)

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from pydantic import ValidationError

from core.config import settings
from models import Notification, User
from schemas.users import PushTokenCreate
from services import expo, notification_worker as worker

OK = {"status": "ok", "id": "ticket"}
NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)


def error(code):
    return {"status": "error", "message": "nope", "details": {"error": code}}


# --- talking to Expo ---


@pytest.fixture
def fake_expo(monkeypatch):
    """A stand-in for Expo. Returns the requests it got; set .reply to change its answer."""

    class Fake:
        def __init__(self):
            self.requests = []

        def reply(self, messages):
            return httpx.Response(200, json={"data": [OK] * len(messages)})

    fake = Fake()

    def handle(request):
        fake.requests.append(request)
        return fake.reply(json.loads(request.content))

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        expo.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs)
    )
    return fake


def send(count):
    return asyncio.run(expo.send_push([{"to": str(n)} for n in range(count)]))


def test_one_bad_message_does_not_block_the_rest(fake_expo):
    def reply(messages):
        if any(message["to"] == "37" for message in messages):
            return httpx.Response(400, json={"errors": [{"code": "VALIDATION_ERROR"}]})
        return httpx.Response(200, json={"data": [OK] * len(messages)})

    fake_expo.reply = reply
    statuses = [ticket["status"] for ticket in send(100)]
    assert statuses == ["ok"] * 37 + ["error"] + ["ok"] * 62


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_other_failures_are_not_split_into_more_requests(fake_expo, status):
    fake_expo.reply = lambda messages: httpx.Response(status)
    assert [ticket["status"] for ticket in send(3)] == ["error"] * 3
    assert len(fake_expo.requests) == 1


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"errors": []}),
        httpx.Response(200, json={"data": [OK]}),  # fewer tickets than messages
    ],
)
def test_unexpected_answers_count_as_failures(fake_expo, reply):
    fake_expo.reply = lambda messages: reply
    assert [ticket["status"] for ticket in send(2)] == ["error"] * 2


@pytest.mark.parametrize("token, header", [("", None), ("secret", "Bearer secret")])
def test_access_token_is_only_sent_when_set(fake_expo, monkeypatch, token, header):
    monkeypatch.setattr(settings, "EXPO_ACCESS_TOKEN", token)
    send(1)
    assert fake_expo.requests[0].headers.get("Authorization") == header


# --- what the worker decides ---


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr(worker, "utcnow", lambda: NOW)


@pytest.fixture
def user():
    return User(id="ana", push_token="old phone")


def notification(age=timedelta(0), **fields):
    defaults = {"status": "pending", "attempts": 1, "push_token": "old phone", "created_at": NOW - age}
    return Notification(user_id="ana", type="new_poll", title="Bali", body="Hi", data={}, **defaults | fields)


def test_retries_slow_down_up_to_an_hour():
    minutes = [worker.retry_delay(n).total_seconds() / 60 for n in range(1, 10)]
    assert minutes == [0.5, 1, 2, 4, 8, 16, 32, 60, 60]
    assert worker.retry_delay(10_000) == timedelta(hours=1)


def test_accepted_message_waits_for_its_receipt(user):
    n = notification(last_error="earlier problem")
    worker.handle_ticket(n, user, OK)
    assert (n.status, n.ticket_id, n.last_error) == ("sent", "ticket", None)
    assert n.next_attempt_at == NOW + timedelta(minutes=15)


@pytest.mark.parametrize("ticket", [{"status": "error", "message": "timeout"}, error("MessageRateExceeded"), error("InvalidCredentials")])
def test_temporary_failures_are_retried(user, ticket):
    n = notification()
    worker.handle_ticket(n, user, ticket)
    assert n.status == "pending"
    assert n.next_attempt_at == NOW + timedelta(seconds=30)
    assert n.last_error
    assert user.push_token == "old phone"


def test_gives_up_after_a_day(user):
    n = notification(age=timedelta(hours=23, minutes=30), attempts=20)
    worker.handle_ticket(n, user, error("MessageRateExceeded"))
    assert (n.status, n.next_attempt_at, n.last_error) == ("failed", None, "MessageRateExceeded")


def test_uninstalled_app_removes_the_token(user):
    n = notification()
    worker.handle_ticket(n, user, error("DeviceNotRegistered"))
    assert (n.status, n.next_attempt_at, user.push_token) == ("failed", None, None)


def test_uninstalled_app_tries_the_users_newer_phone(user):
    user.push_token = "new phone"
    n = notification()
    worker.handle_ticket(n, user, error("DeviceNotRegistered"))
    assert (n.status, user.push_token) == ("pending", "new phone")


def sent(age=timedelta(minutes=15)):
    return notification(age=age, status="sent", ticket_id="ticket", sent_at=NOW - age)


def test_good_receipt_finishes_it(user):
    n = sent()
    worker.handle_receipt(n, user, {"status": "ok"})
    assert (n.status, n.next_attempt_at) == ("delivered", None)


def test_receipt_that_is_not_ready_is_checked_again_later(user):
    n = sent()
    worker.handle_receipt(n, user, None)
    assert (n.status, n.next_attempt_at) == ("sent", NOW + timedelta(minutes=15))

    n = sent(age=timedelta(hours=24))
    worker.handle_receipt(n, user, None)
    assert (n.status, n.next_attempt_at) == ("sent", None)


def test_bad_receipt_sends_it_again(user):
    n = sent()
    worker.handle_receipt(n, user, error("ProviderError"))
    assert (n.status, n.ticket_id) == ("pending", None)
    assert n.next_attempt_at is not None


# --- saving tokens ---


@pytest.mark.parametrize("token", ["ExponentPushToken[abc-123_X]", "ExpoPushToken[abc]"])
def test_expo_tokens_are_accepted(token):
    assert PushTokenCreate(token=token).token == token


@pytest.mark.parametrize("token", ["", "abc", "ExponentPushToken[]", "ExponentPushToken[a b]", "xExpoPushToken[a]", "ExpoPushToken[a]\n"])
def test_other_tokens_are_rejected(token):
    with pytest.raises(ValidationError):
        PushTokenCreate(token=token)

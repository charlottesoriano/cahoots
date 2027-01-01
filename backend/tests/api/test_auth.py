import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from svix.webhooks import Webhook

from core.config import settings
from tests.api.tokens import make_token

HOUR = timedelta(hours=1)
NOW = datetime.now(timezone.utc)


def test_me(api, event):
    assert api("ana", "GET", "/auth/me")["email"] == "ana@example.com"


def get_me(client, token):
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize(
    "token",
    [
        "garbage",
        make_token("ana", exp=NOW - HOUR),
        make_token("ana", iss="https://someone-else.invalid"),
        make_token("ana", key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        make_token("nobody"),  # valid, but the user was never synced
    ],
    ids=["garbage", "expired", "wrong issuer", "wrong key", "unknown user"],
)
def test_bad_tokens_are_rejected(client, event, token):
    assert get_me(client, token).status_code == 401
    # a good token made the same way works, so the one above failed for the right reason
    assert get_me(client, make_token("ana")).status_code == 200


def test_every_route_needs_a_token(client):
    """A new route that forgets authentication fails here."""
    public = {"/", "/health", "/api/v1/webhooks/clerk"}
    spec = client.get("/openapi.json").json()
    checked = 0
    for path, methods in spec["paths"].items():
        if path in public:
            continue
        for method in methods:
            url = path.replace("{", "").replace("}", "")
            assert client.request(method, url).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 20


def clerk(client, **changes):
    data = {
        "id": "eve", "first_name": "Eve", "last_name": "Lee", "image_url": None,
        "primary_email_address_id": "2",
        "email_addresses": [{"id": "1", "email_address": "old@example.com"}, {"id": "2", "email_address": "eve@example.com"}],
    }
    body = json.dumps({"type": "user.created", "data": data | changes})
    now = datetime.now(timezone.utc)
    signature = Webhook(settings.CLERK_WEBHOOK_SIGNING_SECRET).sign("msg", now, body)
    headers = {"svix-id": "msg", "svix-timestamp": str(int(now.timestamp())), "svix-signature": signature}
    return client.post("/api/v1/webhooks/clerk", content=body, headers=headers).status_code


def test_signup_webhook_creates_the_user_once(client, api, sql):
    assert clerk(client) == 200
    assert clerk(client) == 200  # Clerk may send the same event again
    assert sql("SELECT id, email, display_name FROM users") == [("eve", "eve@example.com", "Eve Lee")]
    assert api("eve", "GET", "/auth/me")["id"] == "eve"



def test_signing_up_again_with_the_same_email(client, api, event, sql):
    """ben deleted his account in Clerk, and signs up again with the same email."""
    expense = api("ben", "POST", f"/expenses/{event}/create", {"amount": "9", "description": "Taxi"}, 201)
    addresses = [{"id": "2", "email_address": "ben@example.com"}]
    assert clerk(client, id="ben2", email_addresses=addresses) == 200

    assert api("ben2", "GET", "/auth/me")["email"] == "ben@example.com"
    assert api("ben2", "GET", "/events/all") == []  # a fresh account
    api("ben2", "GET", f"/events/{event}", status=403)

    # nothing changes for the others, and the old signup arriving again doesn't undo it
    assert clerk(client, id="ben", email_addresses=addresses) == 200
    assert api("ana", "GET", f"/expenses/{event}") == [expense]
    assert sql("SELECT email FROM users WHERE id IN ('ben', 'ben2') ORDER BY id") == [
        ("ben@replaced.invalid",), ("ben@example.com",),
    ]


def test_the_same_signup_delivered_many_times_at_once(client, api, event, sql):
    addresses = [{"id": "2", "email_address": "ben@example.com"}]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: clerk(client, id="ben2", email_addresses=addresses), range(16)))
    assert set(results) == {200}
    assert sql("SELECT count(*) FROM users WHERE email = 'ben@example.com'") == [(1,)]


def test_push_token_moves_to_whoever_logged_in_last(api, event, sql):
    tokens = lambda: dict(sql("SELECT id, push_token FROM users WHERE id IN ('ana', 'ben')"))
    api("ben", "POST", "/auth/me/push-token", {"token": "ExponentPushToken[ana]"}, 204)
    assert tokens() == {"ana": None, "ben": "ExponentPushToken[ana]"}
    api("ben", "DELETE", "/auth/me/push-token", status=204)
    assert tokens() == {"ana": None, "ben": None}

"""Things someone could send to break the API. None of them may cause a 500."""
import base64
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest

from database.database import engine
from tests.api.tokens import KEY, make_token

ITEM = {"title": "Hike", "day_index": 0, "sort_order": 0}
EVENT = {"title": "Bali", "start_date": "2027-06-01", "end_date": "2027-06-07"}
MEGABYTE = 1_000_000


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def login(client, token):
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


def test_forged_tokens(client, event):
    header, payload, signature = make_token("ana").split(".")
    someone_else = b64(json.dumps(jwt.decode(make_token("ben"), options={"verify_signature": False})).encode())
    assert login(client, f"{header}.{someone_else}.{signature}") == 401
    assert login(client, f'{b64(b"""{"alg":"none"}""")}.{payload}.') == 401
    assert login(client, f"{b64(b'[' * 100_000)}.{payload}.{signature}") == 401


def test_tokens_that_never_expire_are_refused(client, event):
    token = make_token("ana")
    claims = jwt.decode(token, options={"verify_signature": False})
    del claims["exp"]
    assert login(client, jwt.encode(claims, KEY, algorithm="RS256")) == 401
    assert login(client, token) == 200


@pytest.mark.parametrize("bad", ["a\x00b", "x" * 5001], ids=["null character", "too long"])
def test_text_the_database_cannot_hold(api, event, bad):
    api("ana", "POST", "/events/create", EVENT | {"title": bad}, 422)
    api("ana", "PUT", f"/events/{event}", {"description": bad}, 422)
    api("ben", "POST", f"/itinerary/{event}/create", ITEM | {"location": bad}, 422)
    api("ben", "POST", f"/expenses/{event}/create", {"amount": "1", "description": bad}, 422)
    api("ana", "POST", f"/polls/{event}/create", {"question": "?", "options": ["a", bad]}, 422)
    api("ana", "POST", "/auth/me/push-token", {"token": f"ExpoPushToken[{bad}]"}, 422)


def test_strange_invite_links(api, event):
    api("dan", "POST", f"/invites/{event}/%00/accept", status=422)


@pytest.mark.parametrize("when", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00"])
def test_times_outside_the_calendar(api, event, when):
    api("ben", "POST", f"/itinerary/{event}/create", ITEM | {"start_time": when}, 422)
    api("ana", "POST", f"/polls/{event}/create", {"question": "?", "options": ["a", "b"], "closes_at": when}, 422)


def test_the_first_and_last_possible_times_work(api, event):
    times = {"start_time": "0001-01-01T00:00:00Z", "end_time": "9999-12-31T23:59:59Z"}
    api("ben", "POST", f"/itinerary/{event}/create", ITEM | times)


def test_reordering_too_many_items(api, event):
    items = [{"itinerary_id": str(uuid.uuid4()), "sort_order": 0}] * 501
    api("ben", "PATCH", f"/itinerary/{event}/reorder", items, 422)


def test_huge_requests_are_refused(client, api, event):
    assert api("ana", "POST", "/events/create", EVENT | {"description": "x" * MEGABYTE}, 413)["error"]["code"] == "too_large"

    # the size isn't announced: it is sent in pieces
    headers = {"Authorization": f"Bearer {make_token('ana')}"}
    pieces = (b"x" * 100_000 for _ in range(20))
    assert client.post("/api/v1/events/create", content=pieces, headers=headers).status_code == 413
    assert client.post("/api/v1/webhooks/clerk", content=(b"x" * 100_000 for _ in range(20))).status_code == 413


def test_a_phone_never_belongs_to_two_people(api, event, sql):
    people = ["ana", "ben", "cy", "dan"]
    tokens = ["ExpoPushToken[1]", "ExpoPushToken[2]"]
    with ThreadPoolExecutor(8) as pool:
        for _ in range(8):
            jobs = [(person, token) for person in people for token in tokens]
            list(pool.map(lambda job: api(job[0], "POST", "/auth/me/push-token", {"token": job[1]}, 204), jobs))
            shared = sql("SELECT push_token FROM users WHERE push_token IS NOT NULL GROUP BY 1 HAVING count(*) > 1")
            assert shared == []


def connect(client, event):
    return client.websocket_connect(f"/api/v1/ws/events/{event}")


@pytest.mark.parametrize("message", ["[" * 100_000, b"\x00", "[]"], ids=["deep", "binary", "wrong shape"])
def test_strange_first_socket_messages(client, event, message):
    with connect(client, event) as socket:
        socket.send({"type": "websocket.receive", "bytes" if isinstance(message, bytes) else "text": message})
        assert socket.receive() == {"type": "websocket.close", "code": 1008, "reason": "Invalid message" if message != "[]" else "Expected auth message"}


def test_strange_later_socket_messages_are_ignored(client, api, event):
    with connect(client, event) as socket:
        socket.send_json({"type": "auth", "token": make_token("ana")})
        assert socket.receive_json()["type"] == "presence"
        socket.send_bytes(b"\x00")
        time.sleep(0.1)
        api("ben", "POST", f"/itinerary/{event}/create", ITEM)
        assert socket.receive_json()["type"] == "itinerary.created"


def test_private_data_stays_out_of_the_log():
    assert engine.sync_engine.echo is False
    assert engine.sync_engine.hide_parameters is True

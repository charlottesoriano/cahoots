"""Real-time sync with several clients connected at once.

The database and Clerk are faked: a "token" is just the user's id.
"""
import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core import realtime
from core.permissions import get_event_member
from core.realtime import ConnectionManager, manager
from core.security import get_current_user
from database.database import get_session
from main import app
from models.events import EventMember, EventRole
from models.users import User
from routers import itinerary, websockets

EVENT = uuid.uuid4()
OTHER_EVENT = uuid.uuid4()
USERS = {name: User(id=name, email=f"{name}@example.com", display_name=name.title()) for name in ("ana", "ben", "outsider")}


class FakeSession:
    """Just enough of AsyncSession for the itinerary and websocket routes."""

    items: dict = {}

    def __init__(self, *args):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get(self, model, key, **options):
        return USERS.get(key) if model is User else self.items.get(key)

    def add(self, item):
        self.items[item.id] = item

    async def delete(self, item):
        del self.items[item.id]

    async def execute(self, statement):
        return self  # reorder: .scalars().all() over every item

    def scalars(self):
        return self

    def all(self):
        return list(self.items.values())

    async def flush(self):
        pass

    async def commit(self):
        pass

    async def refresh(self, item):
        item.created_at = item.created_at or datetime.now(timezone.utc)


@pytest.fixture
def client(monkeypatch):
    def verify_token(token):
        if token not in USERS:
            raise HTTPException(401)
        return {"sub": token}

    async def is_member(event_id, user, session):
        return user.id != "outsider"

    monkeypatch.setattr(FakeSession, "items", {})
    async def no_push(*args):
        pass

    monkeypatch.setattr(itinerary, "queue_notifications", no_push)
    monkeypatch.setattr(websockets, "AsyncSession", FakeSession)
    monkeypatch.setattr(websockets, "verify_token", verify_token)
    monkeypatch.setattr(websockets, "is_member", is_member)
    app.dependency_overrides = {
        get_session: lambda: FakeSession(),
        get_current_user: lambda: USERS["ana"],
        get_event_member: lambda: EventMember(event_id=EVENT, user_id="ana", role=EventRole.organizer),
    }
    with TestClient(app) as c:  # "with" keeps every connection on one event loop
        yield c
    app.dependency_overrides = {}
    assert manager.rooms == {}  # nobody lingers after disconnecting


def join(client, event_id=EVENT):
    return client.websocket_connect(f"/api/v1/ws/events/{event_id}")


def auth(ws, name):
    ws.send_json({"type": "auth", "token": name})


def viewers(message):
    assert message["type"] == "presence"
    return [u["id"] for u in message["users"]]


def test_presence_follows_joins_and_leaves(client):
    with join(client) as ana:
        auth(ana, "ana")
        assert viewers(ana.receive_json()) == ["ana"]
        with join(client) as ben:
            auth(ben, "ben")
            assert viewers(ana.receive_json()) == ["ana", "ben"]
            assert viewers(ben.receive_json()) == ["ana", "ben"]
            # leave explicitly: the end of the "with" block cancels ben's route
            # before it can announce that he left, which a real server doesn't do
            ben.close()
            assert viewers(ana.receive_json()) == ["ana"]


def test_same_user_on_two_devices_is_listed_once(client):
    with join(client) as phone, join(client) as tablet:
        auth(phone, "ana")
        phone.receive_json()
        auth(tablet, "ana")
        assert viewers(tablet.receive_json()) == ["ana"]


def test_itinerary_changes_reach_both_clients(client):
    url = f"/api/v1/itinerary/{EVENT}"
    with join(client) as ana, join(client) as ben:
        auth(ana, "ana")
        ana.receive_json()
        auth(ben, "ben")
        ana.receive_json(), ben.receive_json()

        def both_receive(action, response):
            assert response.status_code == 200
            body = response.json()
            expected = {"type": f"itinerary.{action}", "items": body if isinstance(body, list) else [body]}
            assert ana.receive_json() == expected
            assert ben.receive_json() == expected
            return body

        item = both_receive("created", client.post(f"{url}/create", json={"title": "Hike", "day_index": 0, "sort_order": 0}))
        both_receive("updated", client.patch(f"{url}/{item['id']}", json={"title": "Swim"}))
        both_receive("reordered", client.patch(f"{url}/reorder", json=[{"itinerary_id": item["id"], "sort_order": 3}]))
        both_receive("deleted", client.delete(f"{url}/{item['id']}"))


def test_other_events_do_not_receive_changes(client):
    with join(client) as ana, join(client, OTHER_EVENT) as ben:
        auth(ana, "ana")
        ana.receive_json()
        auth(ben, "ben")
        assert viewers(ben.receive_json()) == ["ben"]
        client.post(f"/api/v1/itinerary/{EVENT}/create", json={"title": "Hike", "day_index": 0, "sort_order": 0})
        assert ana.receive_json()["type"] == "itinerary.created"
        # the next thing ben hears is a second join, not the itinerary change
        with join(client, OTHER_EVENT) as ana_elsewhere:
            auth(ana_elsewhere, "ana")
            assert viewers(ben.receive_json()) == ["ben", "ana"]


@pytest.mark.parametrize(
    "message, reason",
    [
        ({"type": "nope"}, "Expected auth message"),
        ({"type": "auth", "token": "garbage"}, "Invalid token"),
        ({"type": "auth", "token": "outsider"}, "Not authorized"),
    ],
)
def test_rejected_clients_never_join(client, message, reason):
    with join(client) as ws:
        ws.send_json(message)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert (closed.value.code, closed.value.reason) == (1008, reason)


class FakeSocket:
    def __init__(self, behaviour="ok"):
        self.behaviour, self.received, self.closed = behaviour, [], False

    async def send_json(self, message):
        if self.behaviour == "broken":
            raise RuntimeError("socket is closed")
        if self.behaviour == "stuck":
            await asyncio.sleep(60)
        self.received.append(message)

    async def close(self, code):
        self.closed = True


@pytest.mark.parametrize("behaviour", ["broken", "stuck"])
def test_bad_socket_is_dropped_without_affecting_others(monkeypatch, behaviour):
    monkeypatch.setattr(realtime, "SEND_TIMEOUT", 0.05)
    room, good, bad = ConnectionManager(), FakeSocket(), FakeSocket(behaviour)

    async def scenario():
        await room.connect(EVENT, good, {"id": "ana"})
        await room.connect(EVENT, bad, {"id": "ben"})

    asyncio.run(scenario())
    assert list(room.rooms[EVENT]) == [good]
    assert bad.closed
    assert good.received[-1] == {"type": "presence", "users": [{"id": "ana"}]}

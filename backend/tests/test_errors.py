import time
import uuid

import pytest
from fastapi.testclient import TestClient

from core.permissions import get_event_member, require_organizer
from core.security import get_current_user
from database.database import get_session
from main import app
from models import EventMember, User

EVENT = uuid.uuid4()


class NoDatabase:
    """Any use of the database is unexpected, and fails."""

    def __getattr__(self, name):
        raise RuntimeError("secret connection details")


@pytest.fixture
def client():
    # raise_server_exceptions=False: return the 500 response like a real server does
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides = {}


@pytest.fixture
def organizer(client):
    member = EventMember(event_id=EVENT, user_id="ana", role="organizer")
    app.dependency_overrides = {
        get_session: lambda: NoDatabase(),
        get_current_user: lambda: User(id="ana"),
        get_event_member: lambda: member,
        require_organizer: lambda: member,
    }
    return client


def error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert list(body) == ["error"] and set(body["error"]) == {"code", "message", "fields"}
    assert body["error"]["code"] == code
    return body["error"]


def test_missing_token(client):
    response = client.get("/api/v1/auth/me")
    assert error(response, 401, "unauthorized")["message"] == "Missing bearer token"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_unknown_route_and_method(client):
    error(client.get("/nope"), 404, "not_found")
    error(client.post("/"), 405, "method_not_allowed")


def test_invalid_input_names_each_field_without_echoing_it(organizer):
    response = organizer.post(
        f"/api/v1/expenses/{EVENT}/create",
        json={"amount": "-5", "description": "private", "split_type": "custom", "shares": [{"amount_owed": "1"}]},
    )
    fields = error(response, 422, "validation_error")["fields"]
    assert {field["field"] for field in fields} == {"amount", "shares.0.user_id"}
    assert "private" not in response.text and "-5" not in response.text


def test_rules_across_fields_are_readable(organizer):
    response = organizer.post(
        f"/api/v1/expenses/{EVENT}/create", json={"amount": "5", "description": "x", "split_type": "custom"}
    )
    assert error(response, 422, "validation_error")["fields"] == [
        {"field": "body", "message": "custom splits need shares"}
    ]


def test_unexpected_errors_hide_the_details(organizer):
    response = organizer.get(f"/api/v1/events/{EVENT}")
    assert error(response, 500, "internal_error")["message"] == "Something went wrong"
    assert "secret" not in response.text


@pytest.mark.parametrize(
    "method, path, field",
    [
        ("PUT", f"/api/v1/events/{EVENT}", "title"),
        ("PATCH", f"/api/v1/itinerary/{EVENT}/{uuid.uuid4()}", "title"),
        ("PATCH", f"/api/v1/itinerary/{EVENT}/{uuid.uuid4()}", "day_index"),
        ("PATCH", f"/api/v1/itinerary/{EVENT}/{uuid.uuid4()}", "sort_order"),
    ],
)
def test_required_fields_cannot_be_set_to_null(organizer, method, path, field):
    fields = error(organizer.request(method, path, json={field: None}), 422, "validation_error")["fields"]
    assert [f["field"] for f in fields] == [field]


@pytest.mark.parametrize("signature", ["v1,bad", "junk", "", "v1,MDAwMA=="])
def test_bad_webhook_signatures_are_a_400(organizer, signature):
    headers = {"svix-id": "m", "svix-timestamp": str(int(time.time())), "svix-signature": signature}
    response = organizer.post("/api/v1/webhooks/clerk", content=b"{}", headers=headers)
    assert error(response, 400, "bad_request")["message"] == "Invalid webhook signature"


def test_docs_show_the_real_error_format(client):
    spec = client.get("/openapi.json").json()
    schema = spec["paths"]["/api/v1/events/create"]["post"]["responses"]["422"]["content"]["application/json"]["schema"]
    assert schema["$ref"].endswith("/ErrorResponse")


def test_health_without_a_database_does_not_say_why(organizer):
    response = organizer.get("/health")
    error(response, 503, "unavailable")
    assert "secret" not in response.text

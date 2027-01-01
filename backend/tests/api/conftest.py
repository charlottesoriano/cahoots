"""Fixtures for tests that go through the whole API, with a real Postgres.

Only Clerk is replaced: tokens are signed with a key made here, and checked by the real
code in core/security.py.
"""
import os
import uuid
from types import SimpleNamespace
from urllib.parse import urlsplit

import psycopg2
import pytest
from fastapi.testclient import TestClient

from core import security
from tests.api.tokens import KEY, make_token

URL = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture(scope="session")
def connection():
    if not URL:
        pytest.skip("set TEST_DATABASE_URL to run the API tests, see plan/phase-9/testing.md")
    if urlsplit(URL).hostname not in ("localhost", "127.0.0.1"):
        pytest.exit("TEST_DATABASE_URL must be a local database: the tests delete everything in it", 1)

    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")  # so the migrations are tested too
    connection = psycopg2.connect(URL)
    connection.autocommit = True
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def client(connection):
    from main import app

    patch = pytest.MonkeyPatch()
    patch.setattr(
        security, "jwks_client",
        SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key())),
    )
    # one client for the whole run: database connections can't move between event loops
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    patch.undo()


@pytest.fixture
def sql(connection):
    """Run a query directly. Starts every test with empty tables."""

    def run(query, *args):
        with connection.cursor() as cursor:
            cursor.execute(query, args)
            return cursor.fetchall() if cursor.description else None

    run("TRUNCATE users CASCADE")  # every other table points at users
    return run


@pytest.fixture
def api(client, sql):
    """api("ana", "GET", "/events/all") -> the JSON body, after checking the status."""

    def call(user_id, method, path, json=None, status=200):
        headers = {"Authorization": f"Bearer {make_token(user_id)}"}
        response = client.request(method, f"/api/v1{path}", json=json, headers=headers)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    return call


@pytest.fixture
def event(api, sql):
    """An event organized by ana, with ben and cy as guests. dan is not in it."""
    for user_id in ("ana", "ben", "cy", "dan"):
        sql(
            "INSERT INTO users (id, email, display_name, push_token) VALUES (%s, %s, %s, %s)",
            user_id, f"{user_id}@example.com", user_id.title(), f"ExponentPushToken[{user_id}]",
        )
    event_id = api("ana", "POST", "/events/create", {"title": "Bali", "start_date": "2027-06-01", "end_date": "2027-06-07"}, 201)["id"]
    for user_id in ("ben", "cy"):
        sql(
            "INSERT INTO event_members (id, event_id, user_id, role) VALUES (%s, %s, %s, 'guest')",
            str(uuid.uuid4()), event_id, user_id,
        )
    return event_id

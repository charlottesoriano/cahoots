import pytest


@pytest.fixture
def accept_path(api, event):
    token = api("ana", "POST", f"/invites/{event}", status=201)["token"]
    return f"/invites/{event}/{token}/accept"


def test_accepting_joins_as_a_guest(api, event, accept_path):
    member = api("dan", "POST", accept_path)
    assert (member["user_id"], member["role"]) == ("dan", "guest")
    assert api("dan", "GET", f"/events/{event}")["id"] == event


def test_accepting_twice_keeps_one_membership(api, event, accept_path, sql):
    assert api("dan", "POST", accept_path)["id"] == api("dan", "POST", accept_path)["id"]
    assert api("ana", "POST", accept_path)["role"] == "organizer"  # not downgraded to guest
    assert sql("SELECT count(*) FROM event_members") == [(4,)]


def test_only_the_organizer_can_invite(api, event):
    api("ben", "POST", f"/invites/{event}", status=403)


def test_unknown_token(api, event):
    api("dan", "POST", f"/invites/{event}/nope/accept", status=404)


def test_token_only_works_for_its_own_event(api, event, accept_path):
    other = api("ana", "POST", "/events/create", {"title": "Other", "start_date": "2027-06-01", "end_date": "2027-06-07"}, 201)["id"]
    api("dan", "POST", accept_path.replace(event, other), status=404)


@pytest.mark.parametrize(
    "query",
    [
        "UPDATE event_invites SET expires_at = now() - interval '1 minute'",
        "UPDATE events SET end_date = current_date - 2",
    ],
    ids=["invite expired", "event is over"],
)
def test_expired_invites(api, event, accept_path, sql, query):
    sql(query)
    api("dan", "POST", accept_path, status=410)

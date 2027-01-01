from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def poll(api, event):
    return api("ana", "POST", f"/polls/{event}/create", {"question": "When?", "options": ["Sept", "Aug", "Oct"]}, 201)


@pytest.fixture
def vote(api, event, poll):
    def vote(user_id, option, status=200):
        body = {"option_id": poll["options"][option]["id"]}
        return api(user_id, "POST", f"/polls/{event}/{poll['id']}/vote", body, status)

    return vote


def voters(poll):
    return [option["voter_ids"] for option in poll["options"]]


def test_voting_again_moves_the_vote(vote):
    vote("ben", 0)
    assert voters(vote("cy", 1)) == [["ben"], ["cy"], []]
    assert voters(vote("ben", 1)) == [[], ["ben", "cy"], []]


def test_double_taps_count_once(api, event, sql):
    # only the first votes can clash, so try it on several polls
    for _ in range(6):
        poll = api("ana", "POST", f"/polls/{event}/create", {"question": "?", "options": ["a", "b", "c"]}, 201)
        path = f"/polls/{event}/{poll['id']}/vote"
        options = [option["id"] for option in poll["options"]]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: api("ben", "POST", path, {"option_id": options[n % 3]}), range(16)))
    assert sql("SELECT count(*) FROM poll_votes") == [(6,)]


def test_only_the_organizer_can_create_and_close(api, event, poll):
    api("ben", "POST", f"/polls/{event}/create", {"question": "?", "options": ["a", "b"]}, 403)
    api("ben", "POST", f"/polls/{event}/{poll['id']}/close", status=403)


def test_closed_polls_keep_their_result(api, event, poll, vote):
    vote("ben", 2)
    closed = api("ana", "POST", f"/polls/{event}/{poll['id']}/close")
    vote("cy", 0, 409)
    assert closed["status"] == "closed"
    assert closed["leading_option_ids"] == [poll["options"][2]["id"]]
    assert api("cy", "GET", f"/polls/{event}") == [closed]


def test_voting_stops_at_closes_at(api, event, poll, vote, sql):
    sql("UPDATE polls SET closes_at = now() - interval '1 second'")
    vote("ben", 0, 409)
    assert api("ben", "GET", f"/polls/{event}/{poll['id']}")["status"] == "closed"


def test_outsiders_and_wrong_options(api, event, poll, vote):
    vote("dan", 0, 403)
    other = api("ana", "POST", f"/polls/{event}/create", {"question": "Where?", "options": ["x", "y"]}, 201)
    body = {"option_id": other["options"][0]["id"]}
    api("ben", "POST", f"/polls/{event}/{poll['id']}/vote", body, 404)

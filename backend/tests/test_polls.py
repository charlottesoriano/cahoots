import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from models import Poll, PollStatus, PollVote
from schemas.polls import PollCreate
from services.polls import build_options, is_open, poll_results

NOW = datetime.now(timezone.utc)
HOUR = timedelta(hours=1)


def make_poll(votes=None, **fields):
    """votes: {label: [user ids]}"""
    votes = votes or {"Beach": [], "Hike": [], "Museum": []}
    options = build_options(list(votes))
    for option in options:
        option.votes = [PollVote(user_id=user_id) for user_id in votes[option.label]]
    return Poll(event_id=uuid.uuid4(), question="Where?", created_by="ana", created_at=NOW, options=options, **fields)


def leading(poll):
    results = poll_results(poll)
    labels = {option.id: option.label for option in results.options}
    return [labels[option_id] for option_id in results.leading_option_ids]


def test_votes_are_counted_per_option():
    results = poll_results(make_poll({"Beach": ["cy", "ben"], "Hike": ["ana"], "Museum": []}))
    assert [(o.label, o.votes, o.voter_ids) for o in results.options] == [
        ("Beach", 2, ["ben", "cy"]),
        ("Hike", 1, ["ana"]),
        ("Museum", 0, []),
    ]


@pytest.mark.parametrize(
    "votes, expected",
    [
        ({"Beach": ["ana", "ben"], "Hike": ["cy"]}, ["Beach"]),
        ({"Beach": ["ana"], "Hike": ["ben"], "Museum": []}, ["Beach", "Hike"]),  # tie
        ({"Beach": [], "Hike": []}, []),  # no votes is not a tie between everything
    ],
)
def test_leading_options(votes, expected):
    assert leading(make_poll(votes)) == expected


def test_options_keep_the_order_they_were_written_in():
    labels = [str(n) for n in range(20, 0, -1)]
    poll = make_poll({label: [] for label in labels})
    poll.options = sorted(poll.options, key=lambda option: option.label)  # the database can return any order
    assert [option.label for option in poll_results(poll).options] == labels


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({}, True),
        ({"closes_at": NOW + HOUR}, True),
        ({"closes_at": NOW - HOUR}, False),
        ({"status": PollStatus.closed}, False),
        ({"status": PollStatus.closed, "closes_at": NOW + HOUR}, False),
    ],
)
def test_poll_is_closed_by_status_or_by_time(fields, expected):
    poll = make_poll(**fields)
    assert is_open(poll) is expected
    assert poll_results(poll).status == (PollStatus.open if expected else PollStatus.closed)


GOOD = {"question": "Where?", "options": ["Beach", "Hike"]}


@pytest.mark.parametrize(
    "extra",
    [
        {"question": "  "},
        {"options": ["Beach"]},
        {"options": ["Beach", " "]},
        {"options": ["Beach", " beach "]},
        {"options": [str(n) for n in range(21)]},
        {"closes_at": NOW - HOUR},
        {"closes_at": (NOW + HOUR).replace(tzinfo=None)},
    ],
)
def test_bad_polls_are_rejected(extra):
    PollCreate(**GOOD, closes_at=NOW + HOUR)
    with pytest.raises(ValidationError):
        PollCreate(**GOOD | extra)

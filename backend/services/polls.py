import uuid
from datetime import datetime, timezone

from models.polls import Poll, PollOption, PollStatus
from schemas.polls import PollOptionRead, PollRead


def is_open(poll: Poll) -> bool:
    """Open means nobody closed it and closes_at hasn't passed.

    Nothing updates `status` when closes_at passes, so always check with this
    instead of reading poll.status directly.
    """
    if poll.status == PollStatus.closed:
        return False
    return poll.closes_at is None or poll.closes_at > datetime.now(timezone.utc)


def build_options(labels: list[str]) -> list[PollOption]:
    # uuid7 ids increase over time (uuid4 ids are random), so sorting by id gives
    # the options back in the order they were written, without a position column
    return [PollOption(id=uuid.uuid7(), label=label) for label in labels]


def poll_results(poll: Poll) -> PollRead:
    """Count the votes. Needs poll.options and each option's votes to be loaded."""
    options = [
        PollOptionRead(
            id=option.id,
            label=option.label,
            votes=len(option.votes),
            voter_ids=sorted(vote.user_id for vote in option.votes),
        )
        for option in sorted(poll.options, key=lambda option: option.id)
    ]
    most = max((option.votes for option in options), default=0)
    return PollRead(
        id=poll.id,
        event_id=poll.event_id,
        question=poll.question,
        status=PollStatus.open if is_open(poll) else PollStatus.closed,
        created_by=poll.created_by,
        closes_at=poll.closes_at,
        created_at=poll.created_at,
        options=options,
        leading_option_ids=[option.id for option in options if most > 0 and option.votes == most],
    )

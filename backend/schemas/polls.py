import uuid
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, field_validator

from models.polls import PollStatus

# surrounding spaces are removed, then something has to be left
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PollCreate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"question": "Which weekend?", "options": ["June 5", "June 12"]},
    ]}}

    question: Text
    options: list[Text] = Field(min_length=2, max_length=20)
    # voting stops at this time. AwareDatetime = a timezone is required, so there
    # is no guessing whose 6pm it is
    closes_at: AwareDatetime | None = None

    @field_validator("options")
    @classmethod
    def no_duplicates(cls, options: list[str]) -> list[str]:
        if len({option.casefold() for option in options}) != len(options):
            raise ValueError("each option can only be listed once")
        return options

    @field_validator("closes_at")
    @classmethod
    def in_the_future(cls, closes_at: datetime | None) -> datetime | None:
        if closes_at is not None and closes_at <= datetime.now(timezone.utc):
            raise ValueError("closes_at must be in the future")
        return closes_at


class VoteCreate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"option_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6"},
    ]}}

    option_id: uuid.UUID


class PollOptionRead(BaseModel):
    id: uuid.UUID
    label: str
    votes: int
    # who picked it. the same message goes to everyone, so this is also how a
    # client finds its own vote
    voter_ids: list[str]


class PollRead(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    question: str
    status: PollStatus
    created_by: str
    closes_at: datetime | None
    created_at: datetime
    options: list[PollOptionRead]
    # the option(s) with the most votes: more than one is a tie, none means no votes
    # yet. once the poll is closed, this is the result
    leading_option_ids: list[uuid.UUID]

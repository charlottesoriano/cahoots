from datetime import datetime, timezone
from typing import Annotated

from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, AwareDatetime, BaseModel, StringConstraints, ValidationError

# for text that can't be empty. surrounding spaces are removed, then something has to be left
# \x00 is a character that Postgres can't save
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]
# for descriptions and other optional text
LongText = Annotated[str, StringConstraints(max_length=5000, pattern=r"^[^\x00]*$")]


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("this date is out of range")


# a time with a timezone, so there is no guessing whose 6pm it is
Time = Annotated[AwareDatetime, AfterValidator(_to_utc)]


def reject_null(value):
    """For edits: a field may be left out, but not set to null.

    Without this, null passes the schema and then breaks on the NOT NULL column.
    """
    if value is None:
        raise ValueError("can't be null, leave it out to keep the current value")
    return value


def raise_invalid_request(error: ValidationError):
    """Answer with the same 422 FastAPI gives when a request body is invalid."""
    raise RequestValidationError([{**e, "loc": ("body", *e["loc"])} for e in error.errors()])


def check_edit(rules: type[BaseModel], saved, changes: dict) -> None:
    """Check fields that depend on each other, like a start and an end, when editing.

    An edit may contain only one of them, so it is combined with what is saved first.
    Edits that don't touch these fields aren't checked.
    """
    if changes.keys().isdisjoint(rules.model_fields):
        return
    try:
        rules.model_validate({field: changes.get(field, getattr(saved, field)) for field in rules.model_fields})
    except ValidationError as error:
        raise_invalid_request(error)

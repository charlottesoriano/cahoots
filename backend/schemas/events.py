import uuid
from datetime import date, datetime

from pydantic import BaseModel, field_validator, model_validator

from schemas.validators import LongText, Text, reject_null


class EventDates(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def check_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date can't be before start_date")
        return self


# Request body for POST /events. Only the fields a client should be able to
# set — id/created_by/created_at are server-assigned.
class EventCreate(EventDates):
    model_config = {"json_schema_extra": {"examples": [
        {"title": "Bali trip", "location": "Ubud", "start_date": "2027-06-01", "end_date": "2027-06-07"},
    ]}}

    title: Text
    description: LongText | None = None
    location: LongText | None = None
    cover_image_url: LongText | None = None

class EventUpdate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"location": "Canggu"},
    ]}}

    title: Text | None = None
    description: LongText | None = None
    location: LongText | None = None
    start_date: date | None = None
    end_date: date | None = None
    cover_image_url: LongText | None = None

    # the other fields are optional on an event, so null is fine there: it clears them
    _not_null = field_validator("title", "start_date", "end_date")(reject_null)

# Response body — built from the Event ORM object via from_attributes.
class EventRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    location: str | None
    start_date: date | None
    end_date: date | None
    cover_image_url: str | None
    created_by: str
    created_at: datetime

    class Config:
        from_attributes = True
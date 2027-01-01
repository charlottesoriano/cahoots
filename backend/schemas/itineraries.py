import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from schemas.validators import Text, reject_null

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
# the trip's first day is 0. the upper limits are the largest number the columns can hold
DayIndex = Annotated[int, Field(ge=0, le=2_147_483_647)]
SortOrder = Annotated[int, Field(ge=-2_147_483_648, le=2_147_483_647)]


class Coordinates(BaseModel):
    latitude: Latitude | None = None
    longitude: Longitude | None = None

    @model_validator(mode="after")
    def check_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude have to be set together")
        return self


# AwareDatetime = a timezone is required, like for polls
class TimeRange(BaseModel):
    start_time: AwareDatetime | None = None
    end_time: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_times(self):
        if self.start_time and self.end_time and self.end_time < self.start_time:
            raise ValueError("end_time can't be before start_time")
        return self


class ItineraryCreate(Coordinates, TimeRange):
    model_config = {"json_schema_extra": {"examples": [
        {"title": "Sunrise hike", "location": "Mount Batur", "day_index": 0, "sort_order": 0, "start_time": "2027-06-01T04:00:00+08:00"},
    ]}}

    title: Text
    description: str | None = None
    location: str | None = None
    day_index: DayIndex
    sort_order: SortOrder

class ItineraryUpdate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"title": "Sunset hike"},
    ]}}

    title: Text | None = None
    description: str | None = None
    location: str | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    day_index: DayIndex | None = None
    sort_order: SortOrder | None = None
    start_time: AwareDatetime | None = None
    end_time: AwareDatetime | None = None

    _not_null = field_validator("title", "day_index", "sort_order")(reject_null)

class ItineraryRead(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    description: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    day_index: int
    sort_order: int
    start_time: datetime | None = None
    end_time: datetime | None = None
    created_by: str
    created_at: datetime
    last_updated_by: str | None = None
    last_updated_at: datetime | None = None

    class Config:
        from_attributes = True

class ItineraryUpdateOrder(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"itinerary_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6", "sort_order": 2},
    ]}}

    itinerary_id: uuid.UUID
    sort_order: SortOrder


import uuid
from datetime import datetime
from pydantic import BaseModel, field_validator

from schemas.validators import reject_null

class ItineraryCreate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"title": "Sunrise hike", "location": "Mount Batur", "day_index": 0, "sort_order": 0, "start_time": "2027-06-01T04:00:00+08:00"},
    ]}}

    title: str
    description: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    day_index: int
    sort_order: int
    start_time: datetime | None = None
    end_time: datetime | None = None

class ItineraryUpdate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"title": "Sunset hike"},
    ]}}

    title: str | None = None
    description: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    day_index: int | None = None
    sort_order: int | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None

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
    sort_order: int


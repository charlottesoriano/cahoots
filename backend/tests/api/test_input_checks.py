import uuid

import pytest

EVENT = {"title": "Bali", "start_date": "2027-06-01", "end_date": "2027-06-07"}
ITEM = {"title": "Hike", "day_index": 0, "sort_order": 0}


def fields(response):
    return {field["field"] for field in response["error"]["fields"]}


@pytest.mark.parametrize("field", ["title", "start_date", "end_date"])
def test_events_need_a_title_and_dates(api, event, field):
    missing = {key: value for key, value in EVENT.items() if key != field}
    assert fields(api("ana", "POST", "/events/create", missing, 422)) == {field}
    assert fields(api("ana", "PUT", f"/events/{event}", {field: None}, 422)) == {field}


@pytest.mark.parametrize("change", [{"title": ""}, {"title": "  "}, {"end_date": "2027-05-31"}])
def test_bad_event_values(api, event, change):
    api("ana", "POST", "/events/create", EVENT | change, 422)
    api("ana", "PUT", f"/events/{event}", change, 422)


def test_one_day_events_and_spaces_around_the_title(api, event):
    created = api("ana", "POST", "/events/create", EVENT | {"title": " Day trip ", "end_date": "2027-06-01"}, 201)
    assert created["title"] == "Day trip"


def test_edited_dates_are_checked_against_the_saved_ones(api, event):
    path = f"/events/{event}"
    api("ana", "PUT", path, {"start_date": "2027-06-08"}, 422)  # the event ends on the 7th
    assert api("ana", "GET", path)["start_date"] == "2027-06-01"
    moved = api("ana", "PUT", path, {"start_date": "2027-07-01", "end_date": "2027-07-03"})
    assert (moved["start_date"], moved["end_date"]) == ("2027-07-01", "2027-07-03")


def test_older_events_without_dates_still_work(api, event, sql):
    sql("UPDATE events SET start_date = NULL, end_date = NULL")
    path = f"/events/{event}"
    assert api("ana", "GET", path)["start_date"] is None
    api("ana", "PUT", path, {"title": "Renamed"})
    assert fields(api("ana", "PUT", path, {"end_date": "2027-06-07"}, 422)) == {"start_date"}


@pytest.mark.parametrize(
    "change",
    [
        {"title": " "},
        {"latitude": 90.1, "longitude": 0},
        {"latitude": -500, "longitude": 0},
        {"latitude": 0, "longitude": 180.1},
        {"latitude": -8.5},
        {"longitude": 115.2},
        {"day_index": -1},
        {"day_index": 2**31},
        {"sort_order": 2**31},
        {"start_time": "2027-06-01T10:00:00+08:00", "end_time": "2027-06-01T09:00:00+08:00"},
        {"start_time": "2027-06-01T10:00:00"},  # no timezone
    ],
)
def test_bad_itinerary_values(api, event, change):
    api("ben", "POST", f"/itinerary/{event}/create", ITEM | change, 422)
    item = api("ben", "POST", f"/itinerary/{event}/create", ITEM)
    api("ben", "PATCH", f"/itinerary/{event}/{item['id']}", change, 422)
    assert api("ben", "GET", f"/itinerary/{event}") == [item]


@pytest.mark.parametrize("latitude, longitude", [(90, 180), (-90, -180), (0, 0), (None, None)])
def test_coordinates_at_the_limits(api, event, latitude, longitude):
    body = ITEM | {"latitude": latitude, "longitude": longitude}
    item = api("ben", "POST", f"/itinerary/{event}/create", body)
    assert (item["latitude"], item["longitude"]) == (latitude, longitude)


def test_edited_coordinates_and_times_are_checked_against_the_saved_ones(api, event):
    body = ITEM | {"latitude": -8.5, "longitude": 115.2, "start_time": "2027-06-01T10:00:00Z"}
    path = f"/itinerary/{event}/{api('ben', 'POST', f'/itinerary/{event}/create', body)['id']}"
    assert api("ben", "PATCH", path, {"latitude": -8.4})["longitude"] == 115.2
    api("ben", "PATCH", path, {"latitude": None}, 422)
    api("ben", "PATCH", path, {"end_time": "2027-06-01T09:00:00Z"}, 422)
    # 17:30 in Bali is 09:30 UTC, before it starts
    api("ben", "PATCH", path, {"end_time": "2027-06-01T17:30:00+08:00"}, 422)
    assert api("ben", "PATCH", path, {"latitude": None, "longitude": None})["latitude"] is None


def test_reorder_rejects_numbers_the_database_cannot_hold(api, event):
    api("ben", "PATCH", f"/itinerary/{event}/reorder", [{"itinerary_id": str(uuid.uuid4()), "sort_order": 2**31}], 422)


def test_blank_expense_descriptions(api, event):
    api("ben", "POST", f"/expenses/{event}/create", {"amount": "5", "description": "  "}, 422)

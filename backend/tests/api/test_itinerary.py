import uuid

import pytest


@pytest.fixture
def add(api, event):
    def add(title, day, order, user_id="ben"):
        return api(user_id, "POST", f"/itinerary/{event}/create", {"title": title, "day_index": day, "sort_order": order})

    return add


def titles(api, event):
    return [item["title"] for item in api("cy", "GET", f"/itinerary/{event}")]


def test_items_are_listed_by_day_then_order(api, event, add):
    add("Museum", 1, 0), add("Dinner", 0, 1), add("Beach", 0, 0)
    assert titles(api, event) == ["Beach", "Dinner", "Museum"]


def test_reorder(api, event, add):
    a, b = add("a", 0, 0), add("b", 0, 1)
    new_order = [{"itinerary_id": a["id"], "sort_order": 5}, {"itinerary_id": b["id"], "sort_order": 2}]
    api("cy", "PATCH", f"/itinerary/{event}/reorder", new_order)
    assert titles(api, event) == ["b", "a"]


def test_reorder_with_an_unknown_item_changes_nothing(api, event, add):
    a, _ = add("a", 0, 0), add("b", 0, 1)
    new_order = [{"itinerary_id": a["id"], "sort_order": 5}, {"itinerary_id": str(uuid.uuid4()), "sort_order": 0}]
    api("cy", "PATCH", f"/itinerary/{event}/reorder", new_order, 404)
    assert titles(api, event) == ["a", "b"]


def test_edit_records_who_did_it(api, event, add):
    edited = api("cy", "PATCH", f"/itinerary/{event}/{add('Hike', 0, 0)['id']}", {"title": "Swim"})
    assert (edited["title"], edited["created_by"], edited["last_updated_by"]) == ("Swim", "ben", "cy")


def test_only_the_organizer_can_delete(api, event, add):
    path = f"/itinerary/{event}/{add('Hike', 0, 0)['id']}"
    api("ben", "DELETE", path, status=403)
    api("ana", "DELETE", path)
    assert titles(api, event) == []


def test_outsiders_and_other_events_are_kept_apart(api, event, add):
    item = add("Hike", 0, 0)
    api("dan", "GET", f"/itinerary/{event}", status=403)
    own = api("dan", "POST", "/events/create", {"title": "Dan's", "start_date": "2027-06-01", "end_date": "2027-06-07"}, 201)["id"]
    # dan organizes this event, but the item isn't in it
    api("dan", "PATCH", f"/itinerary/{own}/{item['id']}", {"title": "x"}, 404)
    api("dan", "DELETE", f"/itinerary/{own}/{item['id']}", status=404)

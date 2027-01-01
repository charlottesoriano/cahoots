def test_creator_becomes_the_organizer(api, event, sql):
    assert sql("SELECT role::text FROM event_members WHERE user_id = 'ana'") == [("organizer",)]


def test_people_only_see_their_own_events(api, event):
    assert [e["id"] for e in api("ben", "GET", "/events/all")] == [event]
    assert api("dan", "GET", "/events/all") == []
    assert api("ben", "GET", f"/events/{event}")["title"] == "Bali"
    api("dan", "GET", f"/events/{event}", status=403)


def test_edit_only_changes_what_is_sent(api, event):
    api("ana", "PUT", f"/events/{event}", {"location": "Ubud"})
    edited = api("ana", "PUT", f"/events/{event}", {"title": "Bali 2027"})
    assert (edited["title"], edited["location"]) == ("Bali 2027", "Ubud")
    assert api("ana", "PUT", f"/events/{event}", {"location": None})["location"] is None


def test_only_the_organizer_can_edit_or_delete(api, event):
    for user_id in ("ben", "dan"):
        api(user_id, "PUT", f"/events/{event}", {"title": "Mine"}, 403)
        api(user_id, "DELETE", f"/events/{event}", status=403)


def test_delete_removes_everything_in_the_event(api, event, sql):
    api("ana", "POST", f"/expenses/{event}/create", {"amount": "10", "description": "Dinner"}, 201)
    poll = api("ana", "POST", f"/polls/{event}/create", {"question": "When?", "options": ["a", "b"]}, 201)
    api("ben", "POST", f"/polls/{event}/{poll['id']}/vote", {"option_id": poll["options"][0]["id"]})
    api("ana", "POST", f"/itinerary/{event}/create", {"title": "Hike", "day_index": 0, "sort_order": 0})
    api("ana", "POST", f"/invites/{event}", status=201)

    api("ana", "DELETE", f"/events/{event}")
    for table in ("events", "event_members", "event_invites", "expenses", "expense_shares", "polls",
                  "poll_options", "poll_votes", "itinerary_items", "notifications"):
        assert sql(f"SELECT count(*) FROM {table}") == [(0,)], table

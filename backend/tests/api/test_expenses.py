from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def add(api, event):
    def add(user_id="ben", status=201, **fields):
        body = {"amount": "10.00", "description": "Dinner"} | fields
        return api(user_id, "POST", f"/expenses/{event}/create", body, status)

    return add


def shares(expense):
    return {share["user_id"]: share["amount_owed"] for share in expense["shares"]}


def test_defaults_to_the_user_and_everyone(add):
    expense = add()
    assert (expense["created_by"], expense["paid_by"]) == ("ben", "ben")
    assert shares(expense) == {"ana": "3.34", "ben": "3.33", "cy": "3.33"}


def test_paid_by_someone_else(add):
    expense = add(paid_by="cy", created_by="ana")  # created_by can't be chosen
    assert (expense["created_by"], expense["paid_by"]) == ("ben", "cy")


@pytest.mark.parametrize("fields", [{"paid_by": "dan"}, {"participants": ["ben", "dan"]}])
def test_everyone_has_to_be_a_member(add, api, event, fields):
    add(status=422, **fields)
    assert api("ben", "GET", f"/expenses/{event}") == []


def test_settlement(api, event, add):
    add("ana", amount="30.00")
    add("ben", amount="9.00", currency="EUR", participants=["cy"])
    eur, usd = api("cy", "GET", f"/expenses/{event}/settlement")
    assert eur["transfers"] == [{"from_user_id": "cy", "to_user_id": "ben", "amount": "9.00"}]
    assert {(t["from_user_id"], t["to_user_id"], t["amount"]) for t in usd["transfers"]} == {
        ("ben", "ana", "10.00"), ("cy", "ana", "10.00"),
    }


def test_edit_and_delete(api, event, add):
    path = f"/expenses/{event}/{add('cy', paid_by='ben')['id']}"
    edited = api("cy", "PATCH", path, {"amount": "30.00"})  # cy added it, ben paid
    assert shares(edited) == {"ana": "10.00", "ben": "10.00", "cy": "10.00"}
    assert api("ben", "GET", f"/expenses/{event}") == [edited]
    api("ben", "DELETE", path)
    assert api("ben", "GET", f"/expenses/{event}") == []


def test_who_can_change_it(api, event, add):
    path = f"/expenses/{event}/{add('ana')['id']}"
    for user_id in ("ben", "dan"):
        api(user_id, "PATCH", path, {"amount": "1.00"}, 403)
        api(user_id, "DELETE", path, status=403)


def test_outsiders_see_nothing(api, event):
    api("dan", "GET", f"/expenses/{event}", status=403)
    api("dan", "GET", f"/expenses/{event}/settlement", status=403)


def test_edits_at_the_same_time_do_not_duplicate_shares(api, event, add, sql):
    path = f"/expenses/{event}/{add()['id']}"
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: api("ben", "PATCH", path, {"amount": f"{n}.00"}), range(1, 17)))
    assert sql("SELECT count(*), sum(amount_owed) = max(e.amount) FROM expense_shares JOIN expenses e ON e.id = expense_id") == [(3, True)]

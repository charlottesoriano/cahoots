import pytest

from services import notification_worker as worker


@pytest.fixture
def add(api, event):
    def add(status=201):
        api("ana", "POST", f"/expenses/{event}/create", {"amount": "10", "description": "Dinner"}, status)

    return add


@pytest.fixture
def expo(monkeypatch):
    """A stand-in for Expo that accepts everything. Collects what was sent."""
    sent = []

    async def send_push(messages):
        sent.extend(messages)
        return [{"status": "ok", "id": message["tag"]} for message in messages]

    async def get_receipts(ids):
        return {id: {"status": "ok"} for id in ids}

    monkeypatch.setattr(worker, "send_push", send_push)
    monkeypatch.setattr(worker, "get_receipts", get_receipts)
    return sent


def statuses(sql):
    return [row[0] for row in sql("SELECT status::text FROM notifications ORDER BY user_id")]


def test_sent_to_the_other_members(client, add, expo, sql):
    add()
    assert statuses(sql) == ["pending", "pending"]

    client.portal.call(worker.process_due)
    assert {m["to"] for m in expo} == {"ExponentPushToken[ben]", "ExponentPushToken[cy]"}
    assert expo[0]["body"] == "Ana added an expense: Dinner (USD 10.00)"
    assert statuses(sql) == ["sent", "sent"]

    sql("UPDATE notifications SET next_attempt_at = now()")  # the 15 minutes are over
    client.portal.call(worker.process_due)
    assert statuses(sql) == ["delivered", "delivered"]
    assert client.portal.call(worker.process_due) == 0
    assert len(expo) == 2


def test_a_change_is_never_saved_without_its_notifications(api, event, add, sql):
    sql("ALTER TABLE notifications ADD CONSTRAINT broken CHECK (false) NOT VALID")
    try:
        add(status=500)
    finally:
        sql("ALTER TABLE notifications DROP CONSTRAINT broken")
    assert api("ana", "GET", f"/expenses/{event}") == []


def test_a_crashed_worker_leaves_the_work_for_the_next_one(client, add, expo, sql):
    add()
    client.portal.call(worker.claim_due)  # takes the rows, then "crashes"
    assert client.portal.call(worker.process_due) == 0  # still reserved
    sql("UPDATE notifications SET next_attempt_at = next_attempt_at - interval '2 minutes'")
    assert client.portal.call(worker.process_due) == 2
    assert len(expo) == 2


def test_old_notifications_and_missing_devices_are_not_sent(client, add, expo, sql):
    add()
    sql("UPDATE notifications SET created_at = now() - interval '25 hours' WHERE user_id = 'ben'")
    sql("UPDATE users SET push_token = NULL WHERE id = 'cy'")
    client.portal.call(worker.process_due)
    assert expo == []
    assert sql("SELECT status::text, last_error FROM notifications ORDER BY user_id") == [
        ("failed", "too old to send"), ("failed", "no device"),
    ]

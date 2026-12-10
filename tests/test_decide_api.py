"""Tests of the HTTP layer of Night Watch.

These cover the error table of Problem Statement Section 8.4, the replay of
an exact duplicate, and the isolation of one session from another.
"""

import pytest
from fastapi.testclient import TestClient

from night_watch.api.decide import coordinator
from night_watch.main import app


@pytest.fixture
def client():
    coordinator._sessions.clear()
    return TestClient(app)


def config(session_id="S-1", accounts=None):
    """A session configuration with one account."""
    return {
        "session_id": session_id,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:30:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 150,
            "accounts": accounts
            or [{"account_id": "A-1", "customer_id": "C-1", "balance": 80000}],
            "rules": {
                "version": "R-1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [],
            },
        },
    }


def customer():
    return {
        "id": "C-1",
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 1460,
        "last_active_days": 1,
        "avg_monthly_out": 30000,
        "home_geo": "Rajshahi",
    }


def transfer(seq, amount=15000, session_id="S-1", account_id="A-1", rail="NPSB",
             ts=None):
    if ts is None:
        ts = f"2026-12-10T23:{seq:02d}:00+06:00"

    return {
        "session_id": session_id,
        "seq": seq,
        "type": "TRANSFER",
        "ts": ts,
        "received_at": ts,
        "customer": customer(),
        "account_id": account_id,
        "amount": amount,
        "rail": rail,
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "X-771",
            "bank": "Eastern Bank",
            "name": "Rakib Traders",
            "first_seen": None,
        },
    }


# ---------------------------------------------------------------------------
# The error table (Section 8.4)
# ---------------------------------------------------------------------------


def test_malformed_json(client):
    response = client.post(
        "/decide",
        content=b"{not json",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"error": "MALFORMED_JSON"}


def test_missing_type(client):
    response = client.post("/decide", json={"session_id": "S-1", "seq": 1})

    assert response.status_code == 400
    assert response.json() == {"error": "MISSING_FIELD"}


def test_unknown_type(client):
    response = client.post(
        "/decide",
        json={"session_id": "S-1", "seq": 1, "type": "NOT_A_TYPE"},
    )

    assert response.status_code == 400
    assert response.json() == {"error": "UNKNOWN_TYPE"}


def test_invalid_field(client):
    response = client.post(
        "/decide",
        json={
            "session_id": "S-1",
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T23:00:00+06:00",
            "received_at": "2026-12-10T23:00:01+06:00",
            "customer": customer(),
            "account_id": "A-1",
            "amount": -5,
            "rail": "NPSB",
            "device_id": "D-1",
            "geo": "Dhaka",
            "counterparty": {
                "account_id": "X-771",
                "bank": "Eastern Bank",
                "name": "Rakib Traders",
                "first_seen": None,
            },
        },
    )

    assert response.status_code == 400
    assert response.json() == {"error": "INVALID_FIELD"}


def test_unknown_session(client):
    response = client.post("/decide", json=transfer(2))

    assert response.status_code == 400
    assert response.json() == {"error": "UNKNOWN_SESSION"}


def test_unknown_account(client):
    client.post("/decide", json=config())

    response = client.post("/decide", json=transfer(2, account_id="A-999"))

    assert response.status_code == 400
    assert response.json() == {"error": "UNKNOWN_ACCOUNT"}


def test_unknown_internal_payee(client):
    client.post("/decide", json=config())

    response = client.post("/decide", json=transfer(2, rail="INTERNAL"))

    assert response.status_code == 400
    assert response.json() == {"error": "UNKNOWN_ACCOUNT"}


def test_stale_seq(client):
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2))

    response = client.post("/decide", json=transfer(2))

    # An exact duplicate replays the first response.
    assert response.status_code == 200
    assert response.json()["decision"] == "APPROVE"


def test_payload_mismatch(client):
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2, amount=15000))

    response = client.post("/decide", json=transfer(2, amount=16000))

    assert response.status_code == 409
    assert response.json() == {"error": "PAYLOAD_MISMATCH"}


def test_compilation_failed(client):
    body = config()
    body["config"]["rules"]["rules"] = [
        {
            "id": "R-BAD",
            "priority": 1,
            "enabled": True,
            "text": "Do something reasonable with the money.",
        }
    ]

    response = client.post("/decide", json=body)

    assert response.status_code == 422
    assert response.json() == {"error": "COMPILATION_FAILED"}


def test_a_failed_session_start_still_takes_its_turn(client):
    body = config()
    body["config"]["rules"]["rules"] = [
        {"id": "R-BAD", "priority": 1, "enabled": True, "text": "Nonsense."}
    ]

    first = client.post("/decide", json=body)
    second = client.post("/decide", json=body)

    assert first.status_code == 422
    assert second.status_code == 422
    assert second.json() == {"error": "COMPILATION_FAILED"}

    # The night still exists, so the next event is not an unknown session.
    response = client.post("/decide", json=transfer(2))

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Duplicate replay and isolation
# ---------------------------------------------------------------------------


def test_an_exact_duplicate_replays_the_first_response(client):
    client.post("/decide", json=config())

    first = client.post("/decide", json=transfer(2))
    second = client.post("/decide", json=transfer(2))

    assert first.status_code == 200
    assert first.json() == second.json()


def test_sessions_are_isolated(client):
    client.post("/decide", json=config("S-1"))
    client.post("/decide", json=config("S-2"))

    first = client.post("/decide", json=transfer(2, session_id="S-1"))
    second = client.post("/decide", json=transfer(2, session_id="S-2"))

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["balance_after"] == 65000
    assert second.json()["balance_after"] == 65000


def test_a_400_does_not_take_the_sequence_turn(client):
    client.post("/decide", json=config())

    bad = client.post("/decide", json=transfer(2, account_id="A-999"))
    good = client.post("/decide", json=transfer(2))

    assert bad.status_code == 400
    assert good.status_code == 200
    assert good.json()["decision"] == "APPROVE"


# ---------------------------------------------------------------------------
# The event time (Section 7.2)
# ---------------------------------------------------------------------------


def test_an_event_that_happened_earlier_is_rejected(client):
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2, ts="2026-12-10T23:00:00+06:00"))

    # The seq 3 event claims to have happened before the seq 2 event.
    response = client.post(
        "/decide",
        json=transfer(3, ts="2026-12-10T22:59:00+06:00"),
    )

    assert response.status_code == 400
    assert response.json() == {"error": "INVALID_FIELD"}


def test_an_event_that_happened_at_the_same_time_is_rejected(client):
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2, ts="2026-12-10T23:00:00+06:00"))

    response = client.post(
        "/decide",
        json=transfer(3, ts="2026-12-10T23:00:00+06:00"),
    )

    assert response.status_code == 400


def test_a_rejected_time_order_does_not_take_the_sequence_turn(client):
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2, ts="2026-12-10T23:00:00+06:00"))

    bad = client.post(
        "/decide",
        json=transfer(3, ts="2026-12-10T22:59:00+06:00"),
    )
    good = client.post("/decide", json=transfer(3, ts="2026-12-10T23:01:00+06:00"))

    assert bad.status_code == 400
    assert good.status_code == 200
    assert good.json()["decision"] == "APPROVE"


def test_received_at_may_not_precede_ts(client):
    client.post("/decide", json=config())

    body = transfer(2)
    body["received_at"] = "2026-12-10T22:00:00+06:00"

    response = client.post("/decide", json=body)

    assert response.status_code == 400
    assert response.json() == {"error": "INVALID_FIELD"}


def test_received_at_may_be_late(client):
    """received_at is delivery time, so it may be far behind ts."""
    client.post("/decide", json=config())

    body = transfer(2, ts="2026-12-10T23:00:00+06:00")
    body["received_at"] = "2026-12-10T23:00:30+06:00"

    response = client.post("/decide", json=body)

    assert response.status_code == 200


def test_received_at_may_be_the_same_as_ts(client):
    """Section 7.2: received_at is never earlier than ts, so it may be equal."""
    client.post("/decide", json=config())

    body = transfer(2, ts="2026-12-10T23:00:00+06:00")
    body["received_at"] = "2026-12-10T23:00:00+06:00"

    response = client.post("/decide", json=body)

    assert response.status_code == 200


def test_an_event_time_may_not_go_backwards_after_a_gap_is_given_up(client):
    """A seq may be missing for good, and the event time still moves on.

    Section 7.2: ts is strictly increasing with seq, so a higher seq always
    happened later. When the gap timeout gives seq 2 up, the night moves past
    it, and the event that follows is still later than the one before the
    gap.
    """
    client.post("/decide", json=config())

    # Seq 2 never arrives. Seq 3 is processed once the gap is given up.
    first = client.post("/decide", json=transfer(3, ts="2026-12-10T23:10:00+06:00"))
    assert first.status_code == 200

    # Seq 4 claims to have happened before seq 3.
    second = client.post("/decide", json=transfer(4, ts="2026-12-10T23:05:00+06:00"))

    assert second.status_code == 400
    assert second.json() == {"error": "INVALID_FIELD"}


def test_the_event_time_is_still_checked_after_several_gaps_are_given_up(client):
    """The check survives a gap of more than one missing seq."""
    client.post("/decide", json=config())

    # Seq 2 and 3 never arrive. Seq 4 is processed once the gap is given up.
    first = client.post("/decide", json=transfer(4, ts="2026-12-10T23:10:00+06:00"))
    assert first.status_code == 200

    second = client.post("/decide", json=transfer(5, ts="2026-12-10T23:09:00+06:00"))

    assert second.status_code == 400
    assert second.json() == {"error": "INVALID_FIELD"}


def test_an_event_after_a_gap_that_happened_later_is_accepted(client):
    """Giving a gap up does not reject the events that follow it."""
    client.post("/decide", json=config())

    first = client.post("/decide", json=transfer(3, ts="2026-12-10T23:10:00+06:00"))
    second = client.post("/decide", json=transfer(4, ts="2026-12-10T23:11:00+06:00"))

    assert first.status_code == 200
    assert second.status_code == 200


def test_a_rejected_event_leaves_the_event_time_where_it_was(client):
    """An event that is rejected changes no state, so it changes no time.

    Section 8.4: an invalid event changes no state, is not stored, and does
    not take its seq's turn. The event that comes after it may therefore
    carry the same event time.
    """
    client.post("/decide", json=config())
    client.post("/decide", json=transfer(2, ts="2026-12-10T23:00:00+06:00"))

    # Seq 3 is rejected: it names an account the night does not have.
    bad = client.post(
        "/decide",
        json=transfer(3, ts="2026-12-10T23:05:00+06:00", account_id="A-999"),
    )
    assert bad.status_code == 400

    # The event that comes after it carries the same event time as the
    # rejected one, and is accepted.
    good = client.post("/decide", json=transfer(3, ts="2026-12-10T23:05:00+06:00"))

    assert good.status_code == 200
    assert good.json()["decision"] == "APPROVE"

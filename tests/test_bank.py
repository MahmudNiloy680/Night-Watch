"""Tests of the bank mechanics and the decision pipeline.

These cover Problem Statement Section 10: the order of the decision
pipeline, the hold capacity of an hour, the freeze, the analyst verdicts,
and the internal transfers.
"""

import pytest
from fastapi.testclient import TestClient

from night_watch.api.decide import coordinator
from night_watch.main import app

pytestmark = pytest.mark.usefixtures("client")


@pytest.fixture
def client():
    coordinator._sessions.clear()
    return TestClient(app)


def customer(customer_id="C-1"):
    return {
        "id": customer_id,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 1460,
        "last_active_days": 1,
        "avg_monthly_out": 30000,
        "home_geo": "Rajshahi",
    }


def start(accounts=None, rules=None, hold_capacity=5, session_id="S-1"):
    return {
        "session_id": session_id,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:30:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": hold_capacity,
            "gap_timeout_ms": 150,
            "accounts": accounts
            or [{"account_id": "A-1", "customer_id": "C-1", "balance": 80000}],
            "rules": rules
            or {
                "version": "R-1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [],
            },
        },
    }


def transfer(seq, amount=15000, rail="NPSB", payee="X-771", account_id="A-1",
             ts=None, session_id="S-1"):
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
            "account_id": payee,
            "bank": "Eastern Bank",
            "name": "Rakib Traders",
            "first_seen": None,
        },
    }


def verdict(seq, ref_seq, value="FRAUD", ts=None):
    if ts is None:
        ts = f"2026-12-10T23:{seq:02d}:00+06:00"

    return {
        "session_id": "S-1",
        "seq": seq,
        "type": "ANALYST_VERDICT",
        "ts": ts,
        "received_at": ts,
        "ref_seq": ref_seq,
        "verdict": value,
    }


HOLD_RULE = {
    "id": "R-HOLD",
    "priority": 10,
    "enabled": True,
    "text": (
        "If the amount is 10000 Taka or more, then hold it for the analysts as mule "
        "activity and keep checking the rest."
    ),
}

DECLINE_FREEZE_RULE = {
    "id": "R-DECLINE",
    "priority": 10,
    "enabled": True,
    "text": (
        "If the amount is 10000 Taka or more, then decline it as an account takeover, "
        "freeze the account, and don't check any further rules."
    ),
}


def rules_with(*rules):
    return {
        "version": "R-1",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": list(rules),
    }


def balance(account_id="A-1"):
    state = coordinator.get_session("S-1").data["state"]
    return state.ledger.balance(account_id)


# ---------------------------------------------------------------------------
# The pipeline order (Section 10.2)
# ---------------------------------------------------------------------------


def test_money_in_is_credited_and_approved(client):
    client.post("/decide", json=start())

    response = client.post(
        "/decide",
        json={
            "session_id": "S-1",
            "seq": 2,
            "type": "SALARY_CREDIT",
            "ts": "2026-12-10T23:00:00+06:00",
            "received_at": "2026-12-10T23:00:00+06:00",
            "customer": customer(),
            "account_id": "A-1",
            "amount": 5000,
            "source": "Acme Ltd",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "APPROVE"
    assert body["reason_codes"] == ["NONE"]
    assert body["matched_rules"] == []
    assert body["balance_after"] == 85000
    assert balance() == 85000


def test_money_in_is_credited_into_a_frozen_account(client):
    client.post("/decide", json=start(rules=rules_with(DECLINE_FREEZE_RULE)))
    client.post("/decide", json=transfer(2, amount=20000))

    response = client.post(
        "/decide",
        json={
            "session_id": "S-1",
            "seq": 3,
            "type": "SALARY_CREDIT",
            "ts": "2026-12-10T23:10:00+06:00",
            "received_at": "2026-12-10T23:10:00+06:00",
            "customer": customer(),
            "account_id": "A-1",
            "amount": 5000,
            "source": "Acme Ltd",
        },
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "APPROVE"
    # The declined transfer changed nothing, so only the salary was credited.
    assert balance() == 85000


def test_insufficient_funds_declines_without_a_rule(client):
    client.post("/decide", json=start())

    response = client.post("/decide", json=transfer(2, amount=90000))

    body = response.json()
    assert body["decision"] == "DECLINE"
    assert body["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert body["matched_rules"] == []
    assert body["actions"] == []
    assert balance() == 80000


def test_a_frozen_account_declines_every_later_money_out(client):
    client.post("/decide", json=start(rules=rules_with(DECLINE_FREEZE_RULE)))

    first = client.post("/decide", json=transfer(2, amount=20000))
    second = client.post("/decide", json=transfer(3, amount=20000))

    assert first.json()["decision"] == "DECLINE"
    assert first.json()["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert second.json()["decision"] == "DECLINE"
    assert second.json()["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert second.json()["matched_rules"] == []
    assert second.json()["actions"] == []


def test_a_hold_reserves_the_money(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE)))

    response = client.post("/decide", json=transfer(2, amount=15000))

    body = response.json()
    assert body["decision"] == "HOLD"
    assert body["reason_codes"] == ["MULE_ACTIVITY"]
    assert body["matched_rules"] == ["R-HOLD"]
    assert body["actions"] == []
    assert body["balance_after"] == 65000
    assert balance() == 65000


# ---------------------------------------------------------------------------
# The hold capacity (Section 10.3)
# ---------------------------------------------------------------------------


def test_the_hold_capacity_is_used_up_within_the_hour(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE), hold_capacity=1))

    first = client.post("/decide", json=transfer(2, amount=15000))
    second = client.post(
        "/decide",
        json=transfer(3, amount=15000, ts="2026-12-10T23:30:00+06:00"),
    )

    assert first.json()["decision"] == "HOLD"
    assert second.json()["decision"] == "APPROVE"
    assert second.json()["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    # The matched rules do not change.
    assert second.json()["matched_rules"] == ["R-HOLD"]


def test_the_hold_capacity_is_given_back_in_the_next_hour(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE), hold_capacity=1))

    first = client.post("/decide", json=transfer(2, amount=15000))
    second = client.post(
        "/decide",
        json=transfer(3, amount=15000, ts="2026-12-11T00:10:00+06:00"),
    )

    assert first.json()["decision"] == "HOLD"
    assert second.json()["decision"] == "HOLD"


# ---------------------------------------------------------------------------
# Analyst verdicts (Section 10.4)
# ---------------------------------------------------------------------------


def test_a_fraud_verdict_releases_the_reserved_money(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE)))
    client.post("/decide", json=transfer(2, amount=15000))

    assert balance() == 65000

    response = client.post("/decide", json=verdict(3, 2, "FRAUD"))

    assert response.status_code == 200
    assert response.json() == {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }
    assert balance() == 80000


def test_a_legit_verdict_keeps_the_reserved_money(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE)))
    client.post("/decide", json=transfer(2, amount=15000))

    client.post("/decide", json=verdict(3, 2, "LEGIT"))

    assert balance() == 65000


def test_a_fraud_verdict_marks_the_payee_as_a_fraudster(client):
    client.post("/decide", json=start(rules=rules_with(HOLD_RULE)))
    client.post("/decide", json=transfer(2, amount=15000))

    client.post("/decide", json=verdict(3, 2, "FRAUD"))

    state = coordinator.get_session("S-1").data["state"]
    assert state.ledger.is_confirmed_fraud("X-771") is True


def test_a_verdict_on_an_unknown_event_has_no_money_effect(client):
    client.post("/decide", json=start())

    client.post("/decide", json=verdict(2, 99, "FRAUD"))

    assert balance() == 80000


# ---------------------------------------------------------------------------
# Internal transfers (Section 10.1)
# ---------------------------------------------------------------------------


def test_an_approved_internal_transfer_credits_the_receiver(client):
    client.post(
        "/decide",
        json=start(
            accounts=[
                {"account_id": "A-1", "customer_id": "C-1", "balance": 80000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 0},
            ]
        ),
    )

    response = client.post(
        "/decide",
        json=transfer(2, amount=15000, rail="INTERNAL", payee="A-2"),
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "APPROVE"
    assert response.json()["balance_after"] == 65000
    assert balance("A-1") == 65000
    assert balance("A-2") == 15000


def test_a_held_internal_transfer_credits_the_receiver_only_when_legit(client):
    client.post(
        "/decide",
        json=start(
            accounts=[
                {"account_id": "A-1", "customer_id": "C-1", "balance": 80000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 0},
            ],
            rules=rules_with(HOLD_RULE),
        ),
    )

    client.post(
        "/decide",
        json=transfer(2, amount=15000, rail="INTERNAL", payee="A-2"),
    )

    assert balance("A-2") == 0

    client.post("/decide", json=verdict(3, 2, "LEGIT"))

    assert balance("A-2") == 15000
    assert balance("A-1") == 65000


def test_a_transfer_to_another_bank_credits_nothing(client):
    client.post(
        "/decide",
        json=start(
            accounts=[
                {"account_id": "A-1", "customer_id": "C-1", "balance": 80000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 0},
            ]
        ),
    )

    client.post("/decide", json=transfer(2, amount=15000, rail="NPSB", payee="X-771"))

    assert balance("A-2") == 0

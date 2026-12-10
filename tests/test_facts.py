

from night_watch.engine.facts import build_facts
from night_watch.engine.history import FeatureHistory
from night_watch.state.ledger import BankLedger


def make_event(**overrides):
    event = {
        "type": "TRANSFER",
        "ts": "2026-12-10T12:30:00+06:00",
        "account_id": "A-101",
        "amount": 5000,
        "customer": {
            "id": "C-101",
            "home_geo": "MYMENSINGH",
            "avg_monthly_out": 10000,
        },
        "geo": "MYMENSINGH",
        "counterparty": {
            "account_id": "A-202",
            "bank": "OTHER",
            "name": "Test",
            "first_seen": None,
        },
    }
    event.update(overrides)
    return event


def test_builds_money_out_builtin_facts():
    ledger = BankLedger({"A-101": 20000, "A-202": 5000}, 2)

    facts = build_facts(
        make_event(),
        ledger,
        FeatureHistory(),
        set(),
    )

    assert facts["account"]["balance"] == 20000
    assert facts["txn"]["hour"] == 12
    assert facts["txn"]["geo_is_home"] is True
    assert facts["txn"]["amount_pct_of_monthly_avg"] == 50


def test_builds_counterparty_facts():
    ledger = BankLedger({"A-101": 20000, "A-202": 5000}, 2)
    ledger.fraudster_accounts.add("A-202")

    facts = build_facts(
        make_event(),
        ledger,
        FeatureHistory(),
        set(),
    )

    assert facts["counterparty"]["is_new"] is True
    assert facts["counterparty"]["confirmed_fraud"] is True
    assert "first_seen_days" not in facts["counterparty"]


def test_computes_only_requested_features():
    ledger = BankLedger({"A-101": 20000}, 2)
    history = FeatureHistory()

    event = make_event()
    history.record({
        **event,
        "ts": "2026-12-10T12:20:00+06:00",
    })

    facts = build_facts(
        event,
        ledger,
        history,
        {"f.out_count_10m", "f.out_sum_30m"},
    )

    assert facts["f"] == {
        "out_count_10m": 1,
        "out_sum_30m": 5000,
    }


def test_beneficiary_add_elapsed_minutes():
    ledger = BankLedger({"A-101": 20000, "A-202": 5000}, 2)
    history = FeatureHistory()

    history.record({
        "type": "BENEFICIARY_ADD",
        "ts": "2026-12-10T12:00:00+06:00",
        "customer": {"id": "C-101"},
        "beneficiary": {"account_id": "A-202"},
    })

    facts = build_facts(
        make_event(),
        ledger,
        history,
        set(),
    )

    assert facts["counterparty"]["mins_since_beneficiary_add"] == 30


def test_non_money_event_does_not_get_transaction_facts():
    ledger = BankLedger({"A-101": 20000}, 2)

    event = {
        "type": "LOGIN",
        "ts": "2026-12-10T12:30:00+06:00",
        "customer": {"id": "C-101"},
        "success": True,
    }

    facts = build_facts(event, ledger, FeatureHistory(), set())

    assert "account" not in facts
    assert "txn" not in facts
    assert "counterparty" not in facts

from datetime import datetime, timedelta, timezone

from night_watch.state.ledger import BankLedger

BD_TIME = timezone(timedelta(hours=6))
TS = datetime(2026, 12, 10, 23, 20, tzinfo=BD_TIME)


def make_ledger(capacity: int = 2) -> BankLedger:
    return BankLedger(
        accounts={
            "A-1": 80_000,
            "A-2": 20_000,
        },
        hold_capacity_per_hour=capacity,
    )


def process(
    ledger: BankLedger,
    *,
    seq: int = 2,
    decision: str = "APPROVE",
    amount: int = 15_000,
    event_type: str = "TRANSFER",
    receiver: str | None = None,
) -> dict:
    return ledger.process_money_out(
        seq=seq,
        account_id="A-1",
        amount=amount,
        event_type=event_type,
        timestamp=TS,
        decision=decision,
        reason_codes=["TEST"],
        matched_rules=["R-1"],
        receiver_account_id=receiver,
    )


def test_approved_transfer_debits_source():
    ledger = make_ledger()

    result = process(ledger)

    assert result["decision"] == "APPROVE"
    assert result["balance_after"] == 65_000
    assert ledger.balance("A-1") == 65_000


def test_approved_internal_transfer_credits_receiver():
    ledger = make_ledger()

    process(ledger, receiver="A-2")

    assert ledger.balance("A-1") == 65_000
    assert ledger.balance("A-2") == 35_000


def test_hold_reserves_funds():
    ledger = make_ledger()

    result = process(ledger, decision="HOLD")

    assert result["decision"] == "HOLD"
    assert result["balance_after"] == 65_000
    assert ledger.balance("A-1") == 65_000
    assert 2 in ledger.holds


def test_fraud_verdict_releases_reserved_funds():
    ledger = make_ledger()
    process(ledger, decision="HOLD")

    resolved = ledger.resolve_hold(
        2,
        "FRAUD",
        payee_account_id="A-PAYEE",
    )

    assert resolved is True
    assert ledger.balance("A-1") == 80_000
    assert ledger.is_confirmed_fraud("A-PAYEE")


def test_legit_verdict_captures_internal_transfer():
    ledger = make_ledger()
    process(ledger, decision="HOLD", receiver="A-2")

    resolved = ledger.resolve_hold(2, "LEGIT")

    assert resolved is True
    assert ledger.balance("A-1") == 65_000
    assert ledger.balance("A-2") == 35_000


def test_repeated_verdict_has_no_effect():
    ledger = make_ledger()
    process(ledger, decision="HOLD")

    assert ledger.resolve_hold(2, "FRAUD") is True
    assert ledger.resolve_hold(2, "LEGIT") is False
    assert ledger.balance("A-1") == 80_000


def test_hold_capacity_converts_extra_hold_to_approve():
    ledger = make_ledger(capacity=1)

    first = process(ledger, seq=2, decision="HOLD")
    second = process(ledger, seq=3, decision="HOLD")

    assert first["decision"] == "HOLD"
    assert second["decision"] == "APPROVE"
    assert second["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert second["matched_rules"] == ["R-1"]
    assert ledger.balance("A-1") == 50_000


def test_frozen_account_declines_outgoing_but_accepts_incoming():
    ledger = make_ledger()
    ledger.accounts["A-1"].frozen = True

    result = process(ledger)

    assert result["decision"] == "DECLINE"
    assert result["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert ledger.balance("A-1") == 80_000

    ledger.credit("A-1", 5_000)
    assert ledger.balance("A-1") == 85_000


def test_insufficient_funds_declines_without_debit():
    ledger = make_ledger()

    result = process(ledger, amount=100_000)

    assert result["decision"] == "DECLINE"
    assert result["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert ledger.balance("A-1") == 80_000


def test_decline_can_freeze_account():
    ledger = make_ledger()

    result = ledger.process_money_out(
        seq=2,
        account_id="A-1",
        amount=15_000,
        event_type="TRANSFER",
        timestamp=TS,
        decision="DECLINE",
        reason_codes=["ACCOUNT_TAKEOVER"],
        matched_rules=["R-ATO-01"],
        freeze_on_decline=True,
    )

    assert result["decision"] == "DECLINE"
    assert ledger.is_frozen("A-1")
    assert ledger.balance("A-1") == 80_000


def test_fraud_verdict_marks_payee_as_fraudster_for_an_approved_transfer():
    ledger = make_ledger()
    process(ledger, decision="APPROVE")

    resolved = ledger.resolve_hold(2, "FRAUD", payee_account_id="X-771")

    # The payee is a fraudster whatever the transfer was decided as, but an
    # approved transfer has no hold to resolve, so there is no money effect.
    assert resolved is False
    assert ledger.is_confirmed_fraud("X-771")
    assert ledger.balance("A-1") == 65_000


def test_fraud_verdict_marks_payee_as_fraudster_for_a_declined_transfer():
    ledger = make_ledger()
    process(ledger, decision="DECLINE")

    resolved = ledger.resolve_hold(2, "FRAUD", payee_account_id="X-771")

    assert resolved is False
    assert ledger.is_confirmed_fraud("X-771")
    assert ledger.balance("A-1") == 80_000


def test_fraud_verdict_marks_payee_as_fraudster_for_a_held_transfer():
    ledger = make_ledger()
    process(ledger, decision="HOLD")

    resolved = ledger.resolve_hold(2, "FRAUD", payee_account_id="X-771")

    assert resolved is True
    assert ledger.is_confirmed_fraud("X-771")


def test_fraud_verdict_does_not_mark_payee_for_a_non_transfer():
    ledger = make_ledger()
    process(ledger, decision="HOLD", event_type="MFS_CASHOUT")

    ledger.resolve_hold(2, "FRAUD", payee_account_id="X-771")

    assert not ledger.is_confirmed_fraud("X-771")


def test_legit_verdict_does_not_mark_payee_as_fraudster():
    ledger = make_ledger()
    process(ledger, decision="HOLD")

    ledger.resolve_hold(2, "LEGIT", payee_account_id="X-771")

    assert not ledger.is_confirmed_fraud("X-771")

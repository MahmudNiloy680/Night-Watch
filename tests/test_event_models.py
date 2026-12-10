import pytest
from pydantic import ValidationError

from night_watch.domain.events import validate_event


def base_event(event_type, **fields):
    return {
        "session_id": "S-014",
        "seq": 1,
        "type": event_type,
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:01+06:00",
        **fields,
    }


CUSTOMER = {
    "id": "C-113",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1460,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Rajshahi",
}


def test_valid_login():
    envelope, payload = validate_event(
        base_event(
            "LOGIN",
            customer=CUSTOMER,
            device_id="D-01",
            geo="Dhaka",
            success=True,
        )
    )

    assert envelope.type == "LOGIN"
    assert payload.success is True


def test_transfer_requires_counterparty():
    with pytest.raises(ValidationError):
        validate_event(
            base_event(
                "TRANSFER",
                customer=CUSTOMER,
                account_id="A-113",
                amount=15000,
                rail="NPSB",
                device_id="D-01",
                geo="Dhaka",
            )
        )


def test_transfer_rejects_zero_amount():
    with pytest.raises(ValidationError):
        validate_event(
            base_event(
                "TRANSFER",
                customer=CUSTOMER,
                account_id="A-113",
                amount=0,
                rail="NPSB",
                device_id="D-01",
                geo="Dhaka",
                counterparty={
                    "account_id": "X-771",
                    "bank": "Eastern Bank",
                    "name": "Example",
                    "first_seen": None,
                },
            )
        )


def test_transfer_accepts_null_memo():
    _, payload = validate_event(
        base_event(
            "TRANSFER",
            customer=CUSTOMER,
            account_id="A-113",
            amount=15000,
            rail="NPSB",
            device_id="D-01",
            geo="Dhaka",
            counterparty={
                "account_id": "X-771",
                "bank": "Eastern Bank",
                "name": "Example",
                "first_seen": None,
            },
            memo=None,
        )
    )

    assert payload.memo is None


def test_login_rejects_string_boolean():
    with pytest.raises(ValidationError):
        validate_event(
            base_event(
                "LOGIN",
                customer=CUSTOMER,
                device_id="D-01",
                geo="Dhaka",
                success="true",
            )
        )


def test_unknown_event_type_is_rejected():
    with pytest.raises(ValidationError):
        validate_event(base_event("UNKNOWN_EVENT"))


def test_unknown_extra_fields_are_ignored():
    envelope, _ = validate_event(
        base_event(
            "SIM_SWAP",
            customer=CUSTOMER,
            additional_field="ignored",
        )
    )

    assert envelope.type == "SIM_SWAP"

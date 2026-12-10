import pytest

from night_watch.domain.validation import (
    RequestValidationError,
    validate_request,
)

CUSTOMER = {
    "id": "C-113",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1460,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Rajshahi",
}


def login(**overrides):
    data = {
        "session_id": "S-014",
        "seq": 1,
        "type": "LOGIN",
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:01+06:00",
        "customer": CUSTOMER,
        "device_id": "D-01",
        "geo": "Dhaka",
        "success": True,
    }
    data.update(overrides)
    return data


def test_valid_request():
    envelope, _ = validate_request(login())
    assert envelope.session_id == "S-014"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ([], "MALFORMED_JSON"),
        ({}, "MISSING_FIELD"),
        (login(type="UNKNOWN"), "UNKNOWN_TYPE"),
        (login(seq=True), "INVALID_FIELD"),
        (login(success="true"), "INVALID_FIELD"),
        (login(customer=None), "MISSING_FIELD"),
        (login(received_at="2026-12-10T22:29:59+06:00"), "INVALID_FIELD"),
    ],
)
def test_error_classification(data, expected):
    with pytest.raises(RequestValidationError) as exc:
        validate_request(data)

    assert exc.value.code == expected


def test_invalid_customer_segment():
    customer = {**CUSTOMER, "segment": "UNKNOWN"}
    with pytest.raises(RequestValidationError) as exc:
        validate_request(login(customer=customer))

    assert exc.value.code == "INVALID_FIELD"

import pytest
from pydantic import ValidationError

from night_watch.domain.models import (
    AccountConfig,
    CustomerProfile,
    EventEnvelope,
    EventType,
    SessionConfig,
)


def test_event_envelope_accepts_valid_event():
    event = EventEnvelope(
        session_id="S-014",
        seq=1,
        type="SESSION_START",
        ts="2026-12-10T22:30:00+06:00",
        received_at="2026-12-10T22:30:01+06:00",
        ignored_field="ignored",
    )

    assert event.type == EventType.SESSION_START
    assert event.seq == 1
    assert event.ts.utcoffset().total_seconds() == 21600


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-12-10T22:30:00Z",
        "2026-12-10T22:30:00+00:00",
        "2026-12-10T22:30:00.123+06:00",
        "not-a-timestamp",
    ],
)
def test_event_envelope_rejects_invalid_timestamp(timestamp):
    with pytest.raises(ValidationError):
        EventEnvelope(
            session_id="S-014",
            seq=1,
            type="SESSION_START",
            ts=timestamp,
            received_at="2026-12-10T22:30:01+06:00",
        )


def test_event_envelope_rejects_boolean_sequence():
    with pytest.raises(ValidationError):
        EventEnvelope(
            session_id="S-014",
            seq=True,
            type="SESSION_START",
            ts="2026-12-10T22:30:00+06:00",
            received_at="2026-12-10T22:30:01+06:00",
        )


def test_customer_profile_allows_zero_monthly_average():
    customer = CustomerProfile(
        id="C-113",
        segment="SALARIED",
        age_band="26-35",
        account_age_days=1460,
        last_active_days=1,
        avg_monthly_out=0,
        home_geo="Rajshahi",
    )

    assert customer.avg_monthly_out == 0


def test_account_config_rejects_negative_balance():
    with pytest.raises(ValidationError):
        AccountConfig(
            account_id="A-113",
            customer_id="C-113",
            balance=-1,
        )


def test_session_config_rejects_duplicate_account():
    account = {
        "account_id": "A-113",
        "customer_id": "C-113",
        "balance": 80000,
    }

    with pytest.raises(ValidationError):
        SessionConfig(
            night_start="2026-12-10T22:30:00+06:00",
            night_end="2026-12-11T02:00:00+06:00",
            hold_capacity_per_hour=10,
            gap_timeout_ms=1500,
            accounts=[account, account],
            rules={},
        )

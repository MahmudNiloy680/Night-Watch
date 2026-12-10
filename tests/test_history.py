
from night_watch.engine.history import FeatureHistory


def event(
    seq: int,
    event_type: str,
    ts: str,
    **payload,
) -> dict:
    return {
        "session_id": "S-1",
        "seq": seq,
        "type": event_type,
        "ts": f"2026-12-10T{ts}+06:00",
        **payload,
    }


def test_out_count_excludes_current_event():
    history = FeatureHistory()
    first = event(
        1, "TRANSFER", "10:00:00",
        account_id="A-1", amount=100,
    )
    current = event(
        2, "TRANSFER", "10:05:00",
        account_id="A-1", amount=200,
    )

    history.record(first)

    assert history.compute("out_count_10m", current) == 1


def test_out_sum_30m_inc_includes_current_event():
    history = FeatureHistory()
    first = event(
        1, "TRANSFER", "10:00:00",
        account_id="A-1", amount=100,
    )
    current = event(
        2, "TRANSFER", "10:05:00",
        account_id="A-1", amount=200,
    )

    history.record(first)

    assert history.compute("out_sum_30m_inc", current) == 300


def test_window_includes_exact_lower_boundary():
    history = FeatureHistory()
    first = event(
        1, "LOGIN", "09:40:00",
        customer={"id": "C-1"},
        success=False,
    )
    current = event(
        2, "LOGIN", "10:00:00",
        customer={"id": "C-1"},
        success=True,
    )

    history.record(first)

    assert history.compute("failed_logins_20m", current) == 1


def test_failed_login_feature_filters_successful_logins():
    history = FeatureHistory()
    history.record(event(
        1, "LOGIN", "10:00:00",
        customer={"id": "C-1"},
        success=True,
    ))
    current = event(
        2, "LOGIN", "10:05:00",
        customer={"id": "C-1"},
        success=False,
    )

    assert history.compute("failed_25m", current) == 0


def test_minutes_since_uses_latest_matching_event():
    history = FeatureHistory()
    history.record(event(
        1, "LOGIN", "09:00:00",
        customer={"id": "C-1"},
        success=False,
    ))
    history.record(event(
        2, "LOGIN", "09:40:00",
        customer={"id": "C-1"},
        success=True,
    ))
    current = event(
        3, "TRANSFER", "10:00:00",
        customer={"id": "C-1"},
        account_id="A-1",
    )

    assert history.compute("mins_since_fail", current) == 60
    assert history.compute("mins_since_login", current) == 20


def test_history_is_isolated_by_feature_key():
    history = FeatureHistory()
    history.record(event(
        1, "TRANSFER", "10:00:00",
        account_id="A-1", amount=100,
    ))
    current = event(
        2, "TRANSFER", "10:05:00",
        account_id="A-2", amount=200,
    )

    assert history.compute("out_count_10m", current) == 0


def test_latest_memo_can_be_missing():
    history = FeatureHistory()
    history.record(event(
        1, "TRANSFER", "10:00:00",
        account_id="A-1", amount=100, memo="old memo",
    ))
    history.record(event(
        2, "TRANSFER", "10:05:00",
        account_id="A-1", amount=100, memo=None,
    ))
    current = event(
        3, "TRANSFER", "10:06:00",
        account_id="A-1", amount=100,
    )

    assert history.compute("last_memo", current) is None


def test_current_event_is_included_for_distinct_agent_count():
    history = FeatureHistory()
    history.record(event(
        1, "MFS_CASHOUT", "10:00:00",
        account_id="A-1", agent_id="AG-1", amount=100,
    ))
    current = event(
        2, "MFS_CASHOUT", "10:05:00",
        account_id="A-1", agent_id="AG-2", amount=100,
    )

    assert history.compute("agents_90m", current) == 2


def test_missing_feature_key_returns_none():
    history = FeatureHistory()
    current = event(
        1, "TRANSFER", "10:00:00",
        amount=100,
    )

    assert history.compute("out_count_10m", current) is None

def test_compute_many_accepts_prefixed_feature_names():
    history = FeatureHistory()

    current = {
        "type": "TRANSFER",
        "ts": "2026-12-10T12:00:00+06:00",
        "account_id": "A-101",
        "amount": 500,
    }

    result = history.compute_many(
        {"f.out_count_10m", "f.out_sum_30m", "event.amount"},
        current,
    )

    assert result == {
        "f.out_count_10m": 0,
        "f.out_sum_30m": 0,
    }

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

OUT_TYPES = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")


def _get(data: dict[str, Any], path: str) -> Any:
    value: Any = data
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _timestamp(event: dict[str, Any]) -> datetime:
    value = event["ts"]
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _same_value(left: Any, right: Any) -> bool:
    """Compare JSON values without Python's bool/int equality shortcut."""
    if type(left) is not type(right):
        return False
    return left == right


def _identity(value: Any) -> str:
    """Create a type-sensitive identity for distinct-value features."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


@dataclass(frozen=True)
class Feature:
    event_types: tuple[str, ...]
    key: str
    metric: str
    window: int | None = None
    include_current: bool = False
    value: str | None = None
    filter_field: str | None = None
    filter_op: str | None = None
    filter_value: Any = None


FEATURES: dict[str, Feature] = {}


def _add(
    names: str | tuple[str, ...],
    event_types: tuple[str, ...],
    key: str,
    metric: str,
    *,
    window: int | None = None,
    include: bool = False,
    value: str | None = None,
    filter_field: str | None = None,
    filter_op: str | None = None,
    filter_value: Any = None,
) -> None:
    if isinstance(names, str):
        names = (names,)

    definition = Feature(
        event_types=event_types,
        key=key,
        metric=metric,
        window=window,
        include_current=include,
        value=value,
        filter_field=filter_field,
        filter_op=filter_op,
        filter_value=filter_value,
    )
    for name in names:
        FEATURES[name] = definition


# Cash-outs and bill payments
_add(
    "agents_90m", ("MFS_CASHOUT",), "account_id", "distinct",
    window=90, include=True, value="agent_id",
)
_add("bills_20m", ("BILL_PAY",), "account_id", "count", window=20)

# Card activity
_add(
    ("card_30m", "card_count_10m", "card_cnt_5m",
     "card_txn_15m", "card_max_30m", "card_max_120m",
     "small_card_10m"),
    ("CARD_TXN",), "card_id", "count",
)
FEATURES["card_30m"] = Feature(("CARD_TXN",), "card_id", "count", 30)
FEATURES["card_count_10m"] = Feature(("CARD_TXN",), "card_id", "count", 10)
FEATURES["card_cnt_5m"] = Feature(("CARD_TXN",), "card_id", "count", 5)
FEATURES["card_txn_15m"] = Feature(("CARD_TXN",), "card_id", "count", 15)
FEATURES["card_max_30m"] = Feature(
    ("CARD_TXN",), "card_id", "max", 30, value="amount"
)
FEATURES["card_max_120m"] = Feature(
    ("CARD_TXN",), "card_id", "max", 120, True, "amount"
)
FEATURES["small_card_10m"] = Feature(
    ("CARD_TXN",), "card_id", "count", 10,
    filter_field="amount", filter_op="lte", filter_value=100,
)

# MFS cash-out activity
_add("cash_count_60m", ("MFS_CASHOUT",), "customer.id", "count", window=60)
_add(
    "cash_max_45m", ("MFS_CASHOUT",), "account_id", "max",
    window=45, value="amount",
)
_add("cashouts_10m", ("MFS_CASHOUT",), "account_id", "count", window=10)

# Transfers to a common payee
_add(
    "cp_senders_30m", ("TRANSFER",), "counterparty.account_id",
    "distinct", window=30, include=True, value="account_id",
)
_add(
    "payers_60m", ("TRANSFER",), "counterparty.account_id",
    "distinct", window=60, value="account_id",
)
_add(
    "senders_15m", ("TRANSFER",), "counterparty.account_id",
    "distinct", window=15, include=True, value="account_id",
)
_add(
    "senders_to_cp_60m", ("TRANSFER",), "counterparty.account_id",
    "distinct", window=60, include=True, value="account_id",
)

# Customer and device activity
_add(
    "cust_amt_60m", ("TRANSFER", "LOGIN"), "customer.id",
    "sum", window=60, value="amount",
)
_add(
    "dev_big_60m", ("TRANSFER", "MFS_CASHOUT"), "device_id",
    "count", window=60, filter_field="amount",
    filter_op="gte", filter_value=10000,
)
_add(
    "dev_fail_30m", ("LOGIN",), "device_id", "count", window=30,
    filter_field="success", filter_op="eq", filter_value=False,
)
_add(
    "dev_people_60m", ("LOGIN", "TRANSFER"), "device_id",
    "distinct", window=60, value="customer.id",
)
_add(
    "devices_60m", ("LOGIN",), "customer.id",
    "distinct", window=60, value="device_id",
)

# Failed logins
_add(
    "failed_25m", ("LOGIN",), "customer.id", "count", window=25,
    filter_field="success", filter_op="eq", filter_value=False,
)
for minutes in (20, 30, 45, 60):
    _add(
        f"failed_logins_{minutes}m",
        ("LOGIN",),
        "customer.id",
        "count",
        window=minutes,
        filter_field="success",
        filter_op="eq",
        filter_value=False,
    )

# Latest earlier event values and elapsed times
_add("last_memo", ("TRANSFER",), "account_id", "last", value="memo")
_add(
    "last_out_memo", ("TRANSFER", "MFS_CASHOUT"),
    "account_id", "last", value="memo",
)
_add(
    "last_reset_method", ("PASSWORD_RESET",),
    "customer.id", "last", value="method",
)
_add(
    "new_device", ("DEVICE_CHANGE",),
    "customer.id", "last", value="new_device_id",
)

_add("mins_since_device_change", ("DEVICE_CHANGE",), "customer.id", "minutes")

_add(
    "mins_since_fail",
    ("LOGIN",),
    "customer.id",
    "minutes",
    filter_field="success",
    filter_op="eq",
    filter_value=False,
)

_add(
    "mins_since_login",
    ("LOGIN",),
    "customer.id",
    "minutes",
    filter_field="success",
    filter_op="eq",
    filter_value=True,
)

_add("mins_since_reset", ("PASSWORD_RESET",), "customer.id", "minutes")
_add("mins_since_sim_swap", ("SIM_SWAP",), "customer.id", "minutes")
_add("mins_since_out", OUT_TYPES, "account_id", "minutes")

# Outgoing payment counts
_add("out_cnt_60m", OUT_TYPES, "account_id", "count", window=60)
for minutes in (10, 15, 20, 25, 30):
    _add(
        f"out_count_{minutes}m",
        OUT_TYPES,
        "account_id",
        "count",
        window=minutes,
    )

# Outgoing payment sums
_add(
    "out_new_sum_90m", ("TRANSFER",), "account_id", "sum",
    window=90, value="amount",
    filter_field="counterparty.first_seen",
    filter_op="missing_or_null",
)
_add(
    "out_sum_30m_inc", OUT_TYPES, "account_id", "sum",
    window=30, include=True, value="amount",
)
for minutes in (15, 30, 60, 90):
    _add(
        f"out_sum_{minutes}m",
        OUT_TYPES,
        "account_id",
        "sum",
        window=minutes,
        value="amount",
    )

_add("tr_max_60m", ("TRANSFER",), "account_id", "max", window=60, value="amount")


def _passes_filter(event: dict[str, Any], feature: Feature) -> bool:
    if feature.filter_field is None:
        return True

    actual = _get(event, feature.filter_field)

    if feature.filter_op == "missing_or_null":
        return actual is None

    expected = feature.filter_value
    if actual is None or type(actual) is not type(expected):
        return False

    if feature.filter_op == "eq":
        return actual == expected
    if feature.filter_op == "lte":
        return actual <= expected
    if feature.filter_op == "gte":
        return actual >= expected

    return False


class FeatureHistory:
    """Per-night history of valid events that reached the rule engine."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []

    def record(self, event: dict[str, Any]) -> None:
        """Record one processed event, in sequence order."""
        self._events.append(deepcopy(event))

    def compute(
        self,
        name: str,
        current: dict[str, Any],
    ) -> int | str | None:
        """Compute one feature for the current event."""
        feature = FEATURES.get(name)
        if feature is None:
            return None

        current_key = _get(current, feature.key)
        if current_key is None:
            return None

        current_ts = _timestamp(current)
        lower_bound = (
            current_ts - timedelta(minutes=feature.window)
            if feature.window is not None
            else None
        )

        candidates = list(self._events)
        if feature.include_current:
            candidates.append(current)

        matched: list[dict[str, Any]] = []
        for past in candidates:
            if past.get("type") not in feature.event_types:
                continue

            past_key = _get(past, feature.key)
            if past_key is None or not _same_value(past_key, current_key):
                continue

            past_ts = _timestamp(past)
            if past_ts > current_ts:
                continue
            if lower_bound is not None and past_ts < lower_bound:
                continue
            if not _passes_filter(past, feature):
                continue

            matched.append(past)

        if feature.metric == "last":
            return _get(matched[-1], feature.value) if matched else None

        if feature.metric == "minutes":
            if not matched:
                return None
            elapsed = current_ts - _timestamp(matched[-1])
            return int(elapsed.total_seconds() // 60)

        if feature.metric == "distinct":
            values = [_get(item, feature.value) for item in matched]
            values = [value for value in values if value is not None]
            return len({_identity(value) for value in values})

        if feature.metric == "count":
            return len(matched)

        values = [_get(item, feature.value) for item in matched]
        values = [
            value for value in values
            if isinstance(value, int) and not isinstance(value, bool)
        ]

        if feature.metric == "sum":
            return sum(values)
        if feature.metric == "max":
            return max(values) if values else None

        return None

    def compute_many(
        self,
        names: set[str] | list[str] | tuple[str, ...],
        current: dict[str, Any],
    ) -> dict[str, int | str | None]:
        """Compute only the feature names read by the active rules."""
        results = {}

        for name in names:
            feature_name = name.removeprefix("f.")

            if feature_name in FEATURES:
                results[name] = self.compute(feature_name, current)

        return results

    def minutes_since_event(
        self,
        event_type: str,
        key: str,
        key_value: Any,
        current: dict[str, Any],
        secondary_key: str | None = None,
        secondary_key_value: Any = None,
    ) -> int | None:
        """Return whole minutes since the latest matching earlier event."""
        current_ts = _timestamp(current)
        latest: dict[str, Any] | None = None

        for past in self._events:
            if past.get("type") != event_type:
                continue
            if not _same_value(_get(past, key), key_value):
                continue
            if secondary_key is not None and not _same_value(
                _get(past, secondary_key), secondary_key_value
            ):
                continue

            past_ts = _timestamp(past)
            if past_ts >= current_ts:
                continue

            if latest is None or past_ts > _timestamp(latest):
                latest = past

        if latest is None:
            return None

        elapsed = current_ts - _timestamp(latest)
        return int(elapsed.total_seconds() // 60)

    def __len__(self) -> int:
        return len(self._events)

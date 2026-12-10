
from datetime import date, datetime
from typing import Any

from night_watch.engine.history import FeatureHistory
from night_watch.state.ledger import BankLedger

MONEY_OUT_TYPES = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY",
}


def _timestamp(event: dict[str, Any]) -> datetime:
    value = event["ts"]
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def build_facts(
    event: dict[str, Any],
    ledger: BankLedger,
    history: FeatureHistory,
    read_facts: set[str],
) -> dict[str, Any]:
    """Build the fact mapping consumed by the rule evaluator."""
    facts: dict[str, Any] = {"event": event}

    event_type = event.get("type")
    is_money_out = event_type in MONEY_OUT_TYPES

    account_id = event.get("account_id")
    customer = event.get("customer")
    customer = customer if isinstance(customer, dict) else {}

    if is_money_out and account_id is not None:
        facts["account"] = {
            "balance": ledger.balance(account_id),
        }

        timestamp = _timestamp(event)
        facts["txn"] = {
            "hour": timestamp.hour,
        }

        geo = event.get("geo")
        home_geo = customer.get("home_geo")

        if geo is not None and home_geo is not None:
            facts["txn"]["geo_is_home"] = geo == home_geo

        amount = event.get("amount")
        average = customer.get("avg_monthly_out")

        if (
            isinstance(amount, int)
            and not isinstance(amount, bool)
            and isinstance(average, int)
            and not isinstance(average, bool)
        ):
            facts["txn"]["amount_pct_of_monthly_avg"] = (
                amount * 100 // max(1, average)
            )

    if event_type == "TRANSFER":
        counterparty = event.get("counterparty")

        if isinstance(counterparty, dict):
            first_seen = counterparty.get("first_seen")
            payee_account_id = counterparty.get("account_id")

            facts["counterparty"] = {
                "is_new": first_seen is None,
            }

            if payee_account_id is not None:
                facts["counterparty"]["confirmed_fraud"] = (
                    ledger.is_confirmed_fraud(payee_account_id)
                )

            first_seen_date = _as_date(first_seen)
            if first_seen_date is not None:
                facts["counterparty"]["first_seen_days"] = (
                    _timestamp(event).date() - first_seen_date
                ).days

            if (
                customer.get("id") is not None
                and payee_account_id is not None
            ):
                minutes = history.minutes_since_event(
                    "BENEFICIARY_ADD",
                    "customer.id",
                    customer["id"],
                    event,
                    secondary_key="beneficiary.account_id",
                    secondary_key_value=payee_account_id,
                )

                if minutes is not None:
                    facts["counterparty"][
                        "mins_since_beneficiary_add"
                    ] = minutes

    feature_names = {
        name for name in read_facts
        if name.startswith("f.")
    }

    feature_values = history.compute_many(feature_names, event)

    if feature_values:
        facts["f"] = {
            name.removeprefix("f."): value
            for name, value in feature_values.items()
        }

    return facts

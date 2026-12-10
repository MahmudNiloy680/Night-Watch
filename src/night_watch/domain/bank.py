"""Bank mechanics and the decision pipeline.

Problem Statement Section 10 gives the order in which a decision is made,
and this module follows it exactly. Every valid, new money event goes through
these steps, and the first step that produces a response ends the pipeline,
except that steps 5 to 7 always follow step 4:

1. **Money coming in.** Credit the amount; respond APPROVE with ``["NONE"]``.
   No rules.
2. **Frozen account.** ``account_id`` is frozen: DECLINE with
   ``["ACCOUNT_FROZEN"]``.
3. **Funds.** Available balance lower than the amount: DECLINE with
   ``["INSUFFICIENT_FUNDS"]``.
4. **Rule engine.** Evaluate the live ruleset.
5. **Hold capacity.** If the decision is HOLD and this hour's capacity is used
   up, the decision becomes APPROVE and the reason becomes
   ``["HOLD_CAPACITY_EXCEEDED"]``.
6. **Freeze.** The final decision is DECLINE and a matched DECLINE rule has
   ``freeze: true``: the account is frozen and the response carries one FREEZE
   action.
7. **Apply and store.** Apply the money effect, set ``balance_after``.

Non-money events skip all of these steps and are answered with a plain ACK.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from night_watch.engine.evaluator import read_facts_in_order
from night_watch.engine.facts import build_facts
from night_watch.engine.history import FeatureHistory
from night_watch.engine.rules import evaluate_rules
from night_watch.state.ledger import BankLedger

__all__ = [
    "MONEY_IN_TYPES",
    "MONEY_OUT_TYPES",
    "Decision",
    "apply_event",
]

Decision = str

#: The event types that bring money into an account (Section 10.1).
MONEY_IN_TYPES = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})

#: The event types that take money out of an account (Section 10.1).
MONEY_OUT_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


def _timestamp(event: dict[str, Any]) -> datetime:
    value = event["ts"]
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _ack() -> dict[str, Any]:
    """The response of an event that is neither money in nor money out."""
    return {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }


def _read_facts(ruleset: dict[str, Any] | None) -> list[str]:
    """The facts the live ruleset reads, in the order it reads them.

    The rules are read in the order they are evaluated (by ascending
    priority, then by id), and each rule's condition is read from the left.
    The response carries the facts in that order.
    """
    if not ruleset:
        return []

    names: list[str] = []

    rules = sorted(
        ruleset.get("rules", []),
        key=lambda rule: (rule.get("priority", 0), rule["id"]),
    )

    for rule in rules:
        if not rule.get("enabled", True):
            continue

        for name in read_facts_in_order(rule["when"]):
            if name not in names:
                names.append(name)

    return names


def _response_facts(facts: dict[str, Any], read_facts: list[str]) -> dict[str, Any]:
    """The facts the response carries.

    Problem Statement Section 8.2: the response carries the value of every
    feature and every built-in fact that an enabled rule of the live ruleset
    reads, with null for a missing value. ``event.*`` fields are never
    echoed, and a fact the keyword table does not define is left out.
    """
    from night_watch.engine.compiler import KNOWN_KEYWORDS

    carried: dict[str, Any] = {}

    for name in read_facts:
        if name.startswith("event."):
            continue

        if name not in KNOWN_KEYWORDS:
            continue

        carried[name] = _fact_value(facts, name)

    return carried


def _fact_value(facts: dict[str, Any], name: str) -> Any:
    """Read one fact out of the built fact mapping."""
    value: Any = facts

    for part in name.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]

    return value


def _explain(
    decision: str,
    reason_codes: list[str],
    matched_rules: list[str],
    facts: dict[str, Any],
) -> str:
    """A human-readable explanation of the decision.

    Problem Statement Section 8.2: the explanation is required on every money
    event. It is not scored, so it only has to be faithful.
    """
    text = decision

    if matched_rules:
        text += " by " + ", ".join(matched_rules)

    if reason_codes:
        text += " (" + ", ".join(reason_codes) + ")"

    if facts:
        readings = ", ".join(
            f"{name}={_render(value)}" for name, value in facts.items()
        )
        text += f"; facts: {readings}"

    return text + "."


def _render(value: Any) -> str:
    """Render a fact value for the explanation."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def apply_event(
    event: dict[str, Any],
    *,
    ledger: BankLedger,
    history: FeatureHistory,
    ruleset: dict[str, Any] | None,
    payees: dict[int, str],
) -> dict[str, Any]:
    """Run one event through the pipeline and return its response.

    ``payees`` is the session's own record of the payee of each transfer,
    which an analyst verdict needs (Section 10.4).
    """
    event_type = event.get("type")

    if event_type in MONEY_IN_TYPES:
        return _money_in(event, ledger)

    if event_type not in MONEY_OUT_TYPES:
        return _ack()

    return _money_out(
        event,
        ledger=ledger,
        history=history,
        ruleset=ruleset,
        payees=payees,
    )


def _money_in(event: dict[str, Any], ledger: BankLedger) -> dict[str, Any]:
    """Step 1: credit the amount and approve.

    Money coming in is always credited, even into a frozen account
    (Section 10.1). No rule is evaluated.
    """
    account_id = event["account_id"]
    amount = event["amount"]

    balance_after = ledger.credit(account_id, amount)

    return {
        "decision": "APPROVE",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
        "balance_after": balance_after,
        "facts": {},
        "explanation": "APPROVE. Money coming in.",
    }


def _money_out(
    event: dict[str, Any],
    *,
    ledger: BankLedger,
    history: FeatureHistory,
    ruleset: dict[str, Any] | None,
    payees: dict[int, str],
) -> dict[str, Any]:
    """Steps 2 to 7: decide a money-out event."""
    account_id = event["account_id"]
    amount = event["amount"]
    read_facts = _read_facts(ruleset)
    facts = build_facts(event, ledger, history, read_facts)

    carried = _response_facts(facts, read_facts)

    # Step 2: a frozen account declines every later money-out event.
    if ledger.is_frozen(account_id):
        return _system_decision(
            "DECLINE",
            "ACCOUNT_FROZEN",
            ledger,
            account_id,
            carried,
        )

    # Step 3: not enough money.
    if ledger.balance(account_id) < amount:
        return _system_decision(
            "DECLINE",
            "INSUFFICIENT_FUNDS",
            ledger,
            account_id,
            carried,
        )

    # Step 4: the live ruleset.
    if ruleset:
        outcome = evaluate_rules(ruleset, facts)
    else:
        # A night whose first ruleset failed to compile has no active rules,
        # so the ruleset default applies (Problem Statement Section 8.4).
        outcome = {
            "decision": "APPROVE",
            "reason_codes": ["NONE"],
            "matched_rules": [],
            "freeze": False,
        }

    decision = outcome["decision"]
    reason_codes = list(outcome["reason_codes"])
    matched_rules = list(outcome["matched_rules"])
    freeze = bool(outcome["freeze"])

    # Step 5: the analysts' capacity for this hour.
    if decision == "HOLD":
        used = ledger.hold_counts.get(_hour_key(_timestamp(event)), 0)

        if used >= ledger.hold_capacity_per_hour:
            decision = "APPROVE"
            reason_codes = ["HOLD_CAPACITY_EXCEEDED"]

    # Step 6: the freeze.
    actions: list[dict[str, Any]] = []

    if decision == "DECLINE" and freeze:
        actions.append({"type": "FREEZE", "account_id": account_id})

    # Step 7: apply the money effect.
    receiver_account_id = _receiver_account_id(event, ledger)

    if event.get("type") == "TRANSFER":
        payee = event.get("counterparty")

        if isinstance(payee, dict):
            payee_account_id = payee.get("account_id")

            if payee_account_id is not None:
                payees[event["seq"]] = payee_account_id

    result = ledger.process_money_out(
        seq=event["seq"],
        account_id=account_id,
        amount=amount,
        event_type=event["type"],
        timestamp=_timestamp(event),
        decision=decision,
        reason_codes=reason_codes,
        matched_rules=matched_rules,
        freeze_on_decline=freeze,
        receiver_account_id=receiver_account_id,
    )

    decision = result["decision"]
    reason_codes = result["reason_codes"]
    matched_rules = result["matched_rules"]

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "actions": actions,
        "balance_after": result["balance_after"],
        "facts": carried,
        "explanation": _explain(decision, reason_codes, matched_rules, carried),
    }


def _system_decision(
    decision: str,
    reason_code: str,
    ledger: BankLedger,
    account_id: str,
    carried: dict[str, Any],
) -> dict[str, Any]:
    """A response the pipeline gives before the rule engine runs.

    Section 10.2: the responses of steps 2 and 3 have no matched rules and
    no actions, and are stored like any other response.
    """
    balance_after = ledger.balance(account_id)

    return {
        "decision": decision,
        "reason_codes": [reason_code],
        "matched_rules": [],
        "actions": [],
        "balance_after": balance_after,
        "facts": carried,
        "explanation": _explain(decision, [reason_code], [], carried),
    }


def _hour_key(timestamp: datetime) -> str:
    """The Dhaka hour an event happened in (Section 10.3)."""
    return timestamp.strftime("%Y-%m-%dT%H")


def _receiver_account_id(
    event: dict[str, Any],
    ledger: BankLedger,
) -> str | None:
    """The account an approved transfer pays, if it is one of the night's.

    Section 10.1: an approved INTERNAL transfer credits the receiving
    account immediately. A transfer to an account of another bank has no
    receiver here.
    """
    if event.get("type") != "TRANSFER":
        return None

    if event.get("rail") != "INTERNAL":
        return None

    counterparty = event.get("counterparty")

    if not isinstance(counterparty, dict):
        return None

    account_id = counterparty.get("account_id")

    if account_id is None or account_id not in ledger.accounts:
        return None

    return account_id

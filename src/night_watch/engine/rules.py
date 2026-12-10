
from typing import Any

from night_watch.engine.evaluator import evaluate_condition


def evaluate_rules(
    ruleset: dict[str, Any],
    facts: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate compiled rules in priority order."""
    default = ruleset["default"]
    decision = default["decision"]
    reason_codes: list[str] = []
    matched_rules: list[str] = []
    freeze = False

    rules = sorted(
        ruleset["rules"],
        key=lambda rule: (rule["priority"], rule["id"]),
    )

    for rule in rules:
        if not rule["enabled"]:
            continue

        if not evaluate_condition(rule["when"], facts):
            continue

        outcome = rule["then"]
        matched_rules.append(rule["id"])
        decision = outcome["decision"]
        reason_codes.append(outcome["reason"])

        if decision == "DECLINE" and outcome["freeze"]:
            freeze = True

        if rule["stop"]:
            break

    if not reason_codes:
        reason_codes = [default["reason"]]

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "freeze": freeze,
    }

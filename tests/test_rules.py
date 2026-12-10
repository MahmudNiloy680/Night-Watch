
from night_watch.engine.rules import evaluate_rules


def test_priority_and_stop():
    ruleset = {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R2",
                "priority": 2,
                "enabled": True,
                "when": {"fact": "event.amount", "op": "gt", "value": 100},
                "then": {
                    "decision": "HOLD",
                    "reason": "MULE_ACTIVITY",
                    "freeze": False,
                },
                "stop": False,
            },
            {
                "id": "R1",
                "priority": 1,
                "enabled": True,
                "when": {"fact": "event.amount", "op": "gt", "value": 100},
                "then": {
                    "decision": "DECLINE",
                    "reason": "ACCOUNT_TAKEOVER",
                    "freeze": True,
                },
                "stop": True,
            },
        ],
    }

    result = evaluate_rules(ruleset, {"event": {"amount": 500}})

    assert result == {
        "decision": "DECLINE",
        "reason_codes": ["ACCOUNT_TAKEOVER"],
        "matched_rules": ["R1"],
        "freeze": True,
    }


def test_disabled_and_unmatched_rules_use_default():
    ruleset = {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R1",
                "priority": 1,
                "enabled": False,
                "when": {"fact": "event.amount", "op": "gt", "value": 0},
                "then": {
                    "decision": "DECLINE",
                    "reason": "CARD_TESTING",
                    "freeze": False,
                },
                "stop": True,
            }
        ],
    }

    result = evaluate_rules(ruleset, {"event": {"amount": 500}})

    assert result == {
        "decision": "APPROVE",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "freeze": False,
    }

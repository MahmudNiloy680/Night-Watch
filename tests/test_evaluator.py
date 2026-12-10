import pytest

from night_watch.engine.evaluator import (
    MISSING,
    _compare,
    collect_read_facts,
    evaluate_condition,
)


def test_eq_and_neq():
    assert _compare(10, "eq", 10)
    assert _compare(10, "neq", 11)
    assert not _compare(10, "eq", 11)


def test_boolean_is_not_integer():
    assert not _compare(True, "eq", 1)
    assert not _compare(False, "gt", -1)


@pytest.mark.parametrize(
    ("operator", "actual", "expected", "result"),
    [
        ("gt", 10, 5, True),
        ("gte", 10, 10, True),
        ("lt", 5, 10, True),
        ("lte", 10, 10, True),
        ("gt", 5, 10, False),
    ],
)
def test_ordered_comparisons(operator, actual, expected, result):
    assert _compare(actual, operator, expected) is result


def test_in_and_not_in():
    assert _compare("TRANSFER", "in", ["TRANSFER", "CARD_TXN"])
    assert _compare("LOGIN", "not_in", ["TRANSFER", "CARD_TXN"])
    assert not _compare("TRANSFER", "in", [])
    assert _compare("TRANSFER", "not_in", [])


def test_missing_and_null():
    assert _compare(MISSING, "is_missing")
    assert _compare(None, "is_missing")
    assert not _compare(MISSING, "neq", 10)
    assert not _compare(None, "eq", None)
    assert not _compare(None, "gt", 0)


def test_contains_any_case_insensitive():
    assert _compare(
        "Invest Bonus Payment",
        "contains_any",
        ["bonus", "salary"],
    )
    assert not _compare(
        "Invest Bonus Payment",
        "contains_any",
        [],
    )


def test_contains_any_unicode_normalization():
    # "é" represented using a combining accent.
    value = "cafe\u0301 payment"

    assert _compare(value, "contains_any", ["CAFÉ"])


def test_all_any_and_not():
    facts = {"amount": 15_000, "type": "TRANSFER"}

    condition = {
        "all": [
            {"fact": "amount", "op": "gte", "value": 10_000},
            {
                "any": [
                    {"fact": "type", "op": "eq", "value": "TRANSFER"},
                    {"fact": "type", "op": "eq", "value": "CARD_TXN"},
                ]
            },
            {
                "not": {
                    "fact": "amount",
                    "op": "lt",
                    "value": 1_000,
                }
            },
        ]
    }

    assert evaluate_condition(condition, facts)


def test_empty_all_and_any():
    assert evaluate_condition({"all": []}, {})
    assert not evaluate_condition({"any": []}, {})


def test_missing_nested_fact():
    condition = {
        "fact": "counterparty.first_seen",
        "op": "is_missing",
    }

    assert evaluate_condition(condition, {})


def test_collect_read_facts():
    condition = {
        "all": [
            {"fact": "account.balance", "op": "lt", "value": 5000},
            {
                "not": {
                    "fact": "counterparty.is_new",
                    "op": "eq",
                    "value": False,
                }
            },
        ]
    }

    assert collect_read_facts(condition) == {
        "account.balance",
        "counterparty.is_new",
    }

def test_contains_any_with_an_empty_string_element():
    """Section 1.4: an empty-string element matches any present string."""
    assert _compare("Invest Bonus Payment", "contains_any", [""])
    assert _compare("", "contains_any", [""])


def test_contains_any_on_a_missing_fact_is_false():
    assert not _compare(MISSING, "contains_any", [""])
    assert not _compare(None, "contains_any", [""])

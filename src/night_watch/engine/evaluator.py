import unicodedata
from collections.abc import Mapping
from typing import Any

MISSING = object()

COMPARISON_OPERATORS = {
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "contains_any",
    "is_missing",
}


def _same_json_type(left: Any, right: Any) -> bool:
    """Compare JSON types without Python's bool/int equality issue."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right)

    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return True

    return type(left) is type(right)


def _strict_equal(left: Any, right: Any) -> bool:
    return _same_json_type(left, right) and left == right


def _resolve_path(facts: Mapping[str, Any], path: str) -> Any:
    """Resolve a dotted fact path from the supplied fact mapping."""
    current: Any = facts

    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return MISSING
        current = current[part]

    return current


def _contains_any(value: Any, candidates: Any) -> bool:
    if not isinstance(value, str) or not isinstance(candidates, list):
        return False

    normalized_value = unicodedata.normalize("NFC", value).lower()

    for candidate in candidates:
        if not isinstance(candidate, str):
            continue

        normalized_candidate = (
            unicodedata.normalize("NFC", candidate).lower()
        )

        # Rule Language Section 1.4: an empty-string element matches any
        # present string, so the empty candidate is kept here.
        if normalized_candidate in normalized_value:
            return True

    return False


def _compare(actual: Any, operator: str, expected: Any = None) -> bool:
    if operator not in COMPARISON_OPERATORS:
        raise ValueError(f"Unsupported operator: {operator}")

    if operator == "is_missing":
        return actual is MISSING or actual is None

    # Missing and null values never match ordinary comparisons.
    if actual is MISSING or actual is None:
        return False

    if operator == "contains_any":
        return _contains_any(actual, expected)

    if operator in {"in", "not_in"}:
        if not isinstance(expected, list):
            return False

        matched = any(
            _strict_equal(actual, candidate)
            for candidate in expected
        )

        return matched if operator == "in" else not matched

    if not _same_json_type(actual, expected):
        return False

    if operator == "eq":
        return actual == expected

    if operator == "neq":
        return actual != expected

    # Ordered comparisons are only meaningful for numbers and strings.
    if not isinstance(actual, (int, float, str)) or isinstance(actual, bool):
        return False

    try:
        if operator == "gt":
            return actual > expected
        if operator == "gte":
            return actual >= expected
        if operator == "lt":
            return actual < expected
        if operator == "lte":
            return actual <= expected
    except TypeError:
        return False

    return False


def evaluate_condition(
    condition: dict[str, Any],
    facts: Mapping[str, Any],
) -> bool:
    """Evaluate one compiled condition tree."""
    if "all" in condition:
        return all(
            evaluate_condition(child, facts)
            for child in condition["all"]
        )

    if "any" in condition:
        return any(
            evaluate_condition(child, facts)
            for child in condition["any"]
        )

    if "not" in condition:
        return not evaluate_condition(condition["not"], facts)

    fact = condition["fact"]
    operator = condition["op"]
    expected = condition.get("value")

    actual = _resolve_path(facts, fact)

    return _compare(actual, operator, expected)


def collect_read_facts(condition: dict[str, Any]) -> set[str]:
    """Return the fact names referenced by a condition tree."""
    if "all" in condition:
        return set().union(
            *(collect_read_facts(child) for child in condition["all"])
        )

    if "any" in condition:
        return set().union(
            *(collect_read_facts(child) for child in condition["any"])
        )

    if "not" in condition:
        return collect_read_facts(condition["not"])

    return {condition["fact"]}


def read_facts_in_order(condition: dict[str, Any]) -> list[str]:
    """Return the fact names of a condition tree, in the order they are read."""
    if "all" in condition:
        names: list[str] = []
        for child in condition["all"]:
            names.extend(read_facts_in_order(child))
        return names

    if "any" in condition:
        names = []
        for child in condition["any"]:
            names.extend(read_facts_in_order(child))
        return names

    if "not" in condition:
        return read_facts_in_order(condition["not"])

    return [condition["fact"]]
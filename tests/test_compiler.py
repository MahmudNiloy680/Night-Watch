"""Tests for the rule compiler (Rule Language Sections 1.1 to 1.8).

The compiler translates a rule's English text into the exact compiled
structure of Section 1.1. These tests pin:

* the published example of Section 1.1 (the three Night 0 rules);
* the boundary, negation, list, grouping and missing-value conventions of
  Section 1.7;
* the failure behaviour of Section 1.8 (the compilation fails loudly rather
  than guessing).
"""

import pytest

from night_watch.engine.compiler import (
    CompilationError,
    compile_rule,
    compile_ruleset,
)

# ---------------------------------------------------------------------------
# The published example (Rule Language, Section 1.1)
# ---------------------------------------------------------------------------

#: The expected condition of R-ATO-02, as printed in the Rule Language.
R_ATO_02_WHEN = {
    "all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {
            "any": [
                {"fact": "event.amount", "op": "gte", "value": 50000},
                {"fact": "f.out_count_10m", "op": "gte", "value": 1},
            ]
        },
    ]
}

#: The expected condition of R-ATO-03, as printed in the Rule Language.
R_ATO_03_WHEN = {
    "all": [
        {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
    ]
}

#: R-ATO-02 as the desk first said it (Night 0, seq 1).
R_ATO_02_FIRST = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer "
    "to a payee they have never paid before, and on top of both of those either the "
    "amount is 50000 Taka or more or the account has already sent 1 or more outgoing "
    "payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 "
    "minutes before this one, then decline it as an account takeover, freeze the "
    "account, and don't check any further rules."
)

#: R-ATO-02 as the desk reworded it (Night 0, seq 5): the outcome first, the
#: condition as a spoken list, "at least" instead of "or more".
R_ATO_02_SECOND = (
    "Decline it as an account takeover and freeze the account when three things come "
    "together: the customer's latest SIM swap was 60 minutes ago or less, it's a "
    "transfer to a payee this customer has never paid before, and either the amount is "
    "at least 50000 Taka or this account already made at least 1 outgoing payment (a "
    "transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before "
    "this one. Once that matches, don't check any further rules."
)

#: R-ATO-03 (Night 0, seq 5).
R_ATO_03 = (
    "If the customer has failed to log in 2 or more times in the 45 minutes before "
    "this event, and their SIM was swapped 60 minutes ago or less, hold it for the "
    "analysts as an account takeover, and keep checking the rest."
)


def test_first_wording_compiles_to_the_published_rule():
    compiled = compile_rule({"id": "R-ATO-02", "text": R_ATO_02_FIRST})

    assert compiled == {
        "id": "R-ATO-02",
        "when": R_ATO_02_WHEN,
        "then": {
            "decision": "DECLINE",
            "reason": "ACCOUNT_TAKEOVER",
            "freeze": True,
        },
        "stop": True,
    }


def test_second_wording_compiles_to_the_same_rule():
    # The same rule said a different way must compile to the same structure.
    compiled = compile_rule({"id": "R-ATO-02", "text": R_ATO_02_SECOND})

    assert compiled["when"] == R_ATO_02_WHEN
    assert compiled["then"] == {
        "decision": "DECLINE",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": True,
    }
    assert compiled["stop"] is True


def test_the_two_wordings_agree_completely():
    first = compile_rule({"id": "R-ATO-02", "text": R_ATO_02_FIRST})
    second = compile_rule({"id": "R-ATO-02", "text": R_ATO_02_SECOND})

    assert first == second


def test_hold_rule_compiles_to_the_published_rule():
    compiled = compile_rule({"id": "R-ATO-03", "text": R_ATO_03})

    assert compiled == {
        "id": "R-ATO-03",
        "when": R_ATO_03_WHEN,
        "then": {
            "decision": "HOLD",
            "reason": "ACCOUNT_TAKEOVER",
            "freeze": False,
        },
        "stop": False,
    }


def test_the_stop_flag_is_always_present_even_when_the_desk_omits_it():
    # Section 1.7 says the stop flag is always said; a rule that does not say
    # it cannot be compiled faithfully.
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the amount is 50000 Taka or more, then decline it as an "
                    "account takeover."
                ),
            }
        )


# ---------------------------------------------------------------------------
# Boundaries (Section 1.7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("phrase", "operator"),
    [
        ("50000 Taka or more", "gte"),
        ("50000 Taka at least", "gte"),
        ("50000 Taka or less", "lte"),
        ("50000 Taka no more than", "lte"),
        ("50000 Taka more than", "gt"),
        ("50000 Taka less than", "lt"),
    ],
)
def test_boundary_words_give_their_operators(phrase, operator):
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                f"If the amount is {phrase}, then decline it as an account takeover "
                "and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.amount",
        "op": operator,
        "value": 50000,
    }


@pytest.mark.parametrize(
    "word",
    [
        "over",
        "under",
        "above",
        "below",
        "up to",
        "within",
        "between",
        "around",
        "about",
    ],
)
def test_the_vague_boundary_words_are_rejected(word):
    """Section 1.7: never "over", "under", "above", "below", "up to",
    "within", "between", "around", "about", or anything vague."""
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    f"If the amount is {word} 50000 Taka, then decline it as an "
                    "account takeover and don't check any further rules."
                ),
            }
        )


@pytest.mark.parametrize(
    ("phrase", "keyword"),
    [
        ("the last sim swap", "f.mins_since_sim_swap"),
        ("the last successful login", "f.mins_since_login"),
        ("the last failed login", "f.mins_since_fail"),
        ("the last password reset", "f.mins_since_reset"),
        ("the last device change", "f.mins_since_device_change"),
        ("the last outgoing payment", "f.mins_since_out"),
    ],
)
@pytest.mark.parametrize(
    ("wording", "operator"),
    [
        ("is {mins} minutes or less", "lte"),
        ("is {mins} minutes or more", "gte"),
        ("is {mins} minutes", "lte"),
        ("was {mins} minutes ago or less", "lte"),
        ("was {mins} minutes ago or more", "gte"),
    ],
)
def test_the_minutes_features_may_be_named_before_the_number(
    phrase, keyword, wording, operator
):
    """The desk may name the feature and then give the number."""
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                f"If the minutes since {phrase} "
                + wording.format(mins=30)
                + ", then decline it as an account takeover "
                "and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": keyword,
        "op": operator,
        "value": 30,
    }


def test_a_window_is_not_a_window_of_the_feature():
    # Section 2: the number of failed logins has windows 20, 30, 45 and 60.
    with pytest.raises(CompilationError, match="not a window"):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the number of failed logins in the last 33 minutes is 2 or more, "
                    "then decline it as an account takeover and don't check any further "
                    "rules."
                ),
            }
        )


# ---------------------------------------------------------------------------
# Negation, lists and missing values (Sections 1.4 and 1.7)
# ---------------------------------------------------------------------------


def test_is_not_equal_to():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the rail is not equal to npsb, then decline it as mule activity "
                "and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.rail",
        "op": "neq",
        "value": "NPSB",
    }


def test_is_one_of_and_is_none_of():
    one_of = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the rail is one of [npsb, beftn], then decline it as mule activity "
                "and don't check any further rules."
            ),
        }
    )
    none_of = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the rail is none of [npsb, beftn], then decline it as mule "
                "activity and don't check any further rules."
            ),
        }
    )

    assert one_of["when"] == {
        "fact": "event.rail",
        "op": "in",
        "value": ["NPSB", "BEFTN"],
    }
    assert none_of["when"] == {
        "fact": "event.rail",
        "op": "not_in",
        "value": ["NPSB", "BEFTN"],
    }


def test_is_missing():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the device id is missing, then decline it as card testing and "
                "don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {"fact": "event.device_id", "op": "is_missing"}


def test_it_is_not_the_case_that_negates_the_whole_group():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If it is not the case that the amount is 50000 Taka or more and the "
                "rail is npsb, then approve it with no fraud reason and don't check any "
                "further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "not": {
            "all": [
                {"fact": "event.amount", "op": "gte", "value": 50000},
                {"fact": "event.rail", "op": "eq", "value": "NPSB"},
            ]
        }
    }


def test_contains_any_of_these():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the memo contains any of these [urgent, refund], then decline it "
                "as a social engineering scam and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.memo",
        "op": "contains_any",
        "value": ["urgent", "refund"],
    }


# ---------------------------------------------------------------------------
# Grouping (Sections 1.3 and 1.7)
# ---------------------------------------------------------------------------


def test_both_and_either():
    both = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If both the amount is 50000 Taka or more and the rail is npsb, then "
                "decline it as an account takeover and don't check any further rules."
            ),
        }
    )
    either = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If either the amount is 50000 Taka or more or the rail is npsb, then "
                "decline it as an account takeover and don't check any further rules."
            ),
        }
    )

    assert both["when"] == {
        "all": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
        ]
    }
    assert either["when"] == {
        "any": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
        ]
    }


def test_a_spoken_list_is_a_group_of_all():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If two things come together: the amount is 50000 Taka or more and the "
                "rail is npsb, then decline it as an account takeover and don't check "
                "any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "all": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
        ]
    }


def test_groups_of_the_same_kind_are_flattened():
    # "A and (B and C)" says exactly what "A, B and C" says, and the published
    # example of Section 1.1 is flat.
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If all of these: the amount is 50000 Taka or more and the rail is npsb "
                "and the device id is missing, then decline it as an account takeover "
                "and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "all": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
            {"fact": "event.device_id", "op": "is_missing"},
        ]
    }


def test_an_any_group_lists_its_members():
    # Section 1.7: "any one of these: ..." lists the members of the group. A
    # plain enumeration is an "any" of the listed items.
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If any one of these: the amount is 50000 Taka or more, the rail is "
                "npsb, and the device id is missing, then decline it as an account "
                "takeover and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "any": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
            {"fact": "event.device_id", "op": "is_missing"},
        ]
    }


# ---------------------------------------------------------------------------
# Outcome words (Section 1.7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("decision_word", "decision"),
    [
        ("approve it", "APPROVE"),
        ("hold it for the analysts", "HOLD"),
        ("decline it", "DECLINE"),
    ],
)
def test_the_decision_words(decision_word, decision):
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                f"If the amount is 50000 Taka or more, then {decision_word} as an "
                "account takeover and don't check any further rules."
            ),
        }
    )

    assert compiled["then"]["decision"] == decision


@pytest.mark.parametrize(
    ("reason_phrase", "reason"),
    [
        ("as an account takeover", "ACCOUNT_TAKEOVER"),
        ("as mule activity", "MULE_ACTIVITY"),
        ("as a social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
        ("as card testing", "CARD_TESTING"),
        ("as a dormant reactivation", "DORMANT_REACTIVATION"),
        ("with no fraud reason", "NONE"),
    ],
)
def test_the_reason_words(reason_phrase, reason):
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the amount is 50000 Taka or more, then decline it "
                f"{reason_phrase} and don't check any further rules."
            ),
        }
    )

    assert compiled["then"]["reason"] == reason


def test_the_freeze_flag():
    frozen = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the amount is 50000 Taka or more, then decline it as an account "
                "takeover, freeze the account, and don't check any further rules."
            ),
        }
    )
    not_frozen = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the amount is 50000 Taka or more, then decline it as an account "
                "takeover and don't check any further rules."
            ),
        }
    )

    assert frozen["then"]["freeze"] is True
    assert not_frozen["then"]["freeze"] is False


def test_the_outcome_may_come_first():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "Hold it for the analysts as an account takeover when the amount is "
                "50000 Taka or more, and keep checking the rest."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.amount",
        "op": "gte",
        "value": 50000,
    }
    assert compiled["then"] == {
        "decision": "HOLD",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": False,
    }
    assert compiled["stop"] is False


def test_a_rule_with_two_decisions_fails():
    with pytest.raises(CompilationError, match="two different decisions"):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the amount is 50000 Taka or more, then approve it and decline "
                    "it as an account takeover and don't check any further rules."
                ),
            }
        )


# ---------------------------------------------------------------------------
# Failures (Section 1.8)
# ---------------------------------------------------------------------------


def test_a_rule_without_text_fails():
    with pytest.raises(CompilationError, match="no text"):
        compile_rule({"id": "R-1"})


def test_a_rule_without_a_condition_fails():
    with pytest.raises(CompilationError, match="no condition"):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "Decline it as an account takeover and don't check any further rules."
                ),
            }
        )


def test_a_rule_without_an_outcome_fails():
    with pytest.raises(CompilationError, match="no outcome"):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the amount is 50000 Taka or more, then don't check any further "
                    "rules."
                ),
            }
        )


def test_an_unknown_keyword_fails():
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the customer's balance of goodwill is 50000 Taka or more, then "
                    "decline it as an account takeover and don't check any further rules."
                ),
            }
        )


def test_a_leftover_fragment_of_text_fails():
    # The compiler must not ignore the words it does not understand.
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the amount is 50000 Taka or more, then decline it as an account "
                    "takeover, freeze the account, and don't check any further rules, "
                    "unless the customer is very rich."
                ),
            }
        )


def test_a_quoted_open_text_value_is_not_read_as_vocabulary():
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                'If the memo is "the amount is 50000 Taka or more", then decline it as '
                "a social engineering scam and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.memo",
        "op": "eq",
        "value": "the amount is 50000 Taka or more",
    }


# ---------------------------------------------------------------------------
# The ruleset (Section 1.8)
# ---------------------------------------------------------------------------


def test_compile_ruleset_keeps_the_version_and_default():
    compiled = compile_ruleset(
        {
            "version": 3,
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {"id": "R-ATO-02", "text": R_ATO_02_FIRST, "priority": 1},
                {"id": "R-ATO-03", "text": R_ATO_03, "priority": 2, "enabled": False},
            ],
        }
    )

    assert compiled["version"] == 3
    assert compiled["default"] == {"decision": "APPROVE", "reason": "NONE"}
    assert [rule["id"] for rule in compiled["rules"]] == ["R-ATO-02", "R-ATO-03"]
    assert compiled["rules"][0]["when"] == R_ATO_02_WHEN
    assert compiled["rules"][0]["priority"] == 1
    assert compiled["rules"][0]["enabled"] is True
    assert compiled["rules"][1]["enabled"] is False


def test_a_ruleset_without_a_default_fails():
    with pytest.raises(CompilationError, match="no default"):
        compile_ruleset({"version": 1, "rules": []})


def test_a_ruleset_without_rules_fails():
    with pytest.raises(CompilationError, match="no rules"):
        compile_ruleset({"version": 1, "default": {"decision": "APPROVE"}})


def test_one_bad_rule_fails_the_whole_ruleset():
    with pytest.raises(CompilationError):
        compile_ruleset(
            {
                "version": 1,
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {"id": "R-ATO-02", "text": R_ATO_02_FIRST},
                    {"id": "R-BAD", "text": "Do something reasonable."},
                ],
            }
        )


def test_the_compilation_error_carries_the_rule_id():
    with pytest.raises(CompilationError) as exc:
        compile_rule({"id": "R-BAD", "text": "Do something reasonable."})

    assert exc.value.rule_id == "R-BAD"
    assert exc.value.code == "COMPILATION_FAILED"


# ---------------------------------------------------------------------------
# The wording Section 1.7 forbids
# ---------------------------------------------------------------------------


def test_unless_is_rejected():
    """Section 1.7: "'Unless' is never used."""
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    "If the rail is npsb unless the amount is 50000 Taka, then "
                    "decline it as an account takeover and don't check any "
                    "further rules."
                ),
            }
        )


@pytest.mark.parametrize("word", ["stop", "block", "reject", "flag", "allow"])
def test_the_forbidden_outcome_words_are_rejected(word):
    """Section 1.7: the words "stop", "block", "reject", "flag" and "allow"
    are never used for an outcome."""
    with pytest.raises(CompilationError):
        compile_rule(
            {
                "id": "R-1",
                "text": (
                    f"If the amount is 50000 Taka, then {word} it as an account "
                    "takeover and don't check any further rules."
                ),
            }
        )


def test_a_forbidden_word_inside_a_quoted_value_is_a_value_not_vocabulary():
    """A quoted open text value keeps its words: they are never vocabulary."""
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the memo is \"unless\", then decline it as an account "
                "takeover and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {"fact": "event.memo", "op": "eq", "value": "unless"}


def test_a_forbidden_word_inside_a_longer_word_is_not_the_forbidden_word():
    """Only the word itself is forbidden, not a word that contains it."""
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If the payee's name is \"overlord\", then decline it as an "
                "account takeover and don't check any further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "fact": "event.counterparty.name",
        "op": "eq",
        "value": "overlord",
    }


def test_a_group_may_be_enumerated_with_commas():
    """Section 1.7: a group is said as "all of these: ..."."""
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If all of these: the rail is npsb, the amount is 50000 Taka, "
                "then decline it as an account takeover and don't check any "
                "further rules."
            ),
        }
    )

    assert compiled["when"] == {
        "all": [
            {"fact": "event.rail", "op": "eq", "value": "NPSB"},
            {"fact": "event.amount", "op": "eq", "value": 50000},
        ]
    }


def test_a_spoken_list_without_come_together_is_a_group_of_all():
    """Section 1.7: a spoken list ("three things: ...") is a group of "all"."""
    compiled = compile_rule(
        {
            "id": "R-1",
            "text": (
                "If three things: the rail is npsb, the amount is 50000 Taka, "
                'and the geo is "Dhaka", then decline it as an account '
                "takeover and don't check any further rules."
            ),
        }
    )

    assert set(compiled["when"]) == {"all"}
    assert {
        (leaf["fact"], leaf["op"], leaf["value"]) for leaf in compiled["when"]["all"]
    } == {
        ("event.rail", "eq", "NPSB"),
        ("event.amount", "eq", 50000),
        ("event.geo", "eq", "Dhaka"),
    }

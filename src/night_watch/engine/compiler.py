"""Translate a rule's English text into the exact compiled rule structure.

The bank speaks in free-form English (Rule Language Section 1.7), but the
*meaning* is fixed: every phrase of a rule's text links to exactly one row of
the keyword table (Section 2). This module performs that linking.

The translation is deliberately table-driven rather than a general natural
language parser:

* a lexicon maps the desk's spoken phrases to keyword-table facts;
* a structural parser recognises grouping, boundaries, negation and lists, and
  assembles them into the condition tree of Section 1.3;
* the outcome words of Section 1.7 are recognised separately and always
  produce ``then`` and ``stop``.

Anything that cannot be linked faithfully raises :class:`CompilationError`,
which the API layer answers with HTTP 422 ``COMPILATION_FAILED``
(Rule Language Section 1.8). The compiler never guesses: a missing keyword, an
unknown number, an unrecognised boundary word or a leftover fragment of text
all fail the compilation rather than produce a plausible wrong rule.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = [
    "CompilationError",
    "compile_rule",
    "compile_ruleset",
]


class CompilationError(Exception):
    """A rule's text could not be translated into the rule language.

    Rule Language Section 1.8: the event that carried the ruleset still takes
    its seq's turn and a duplicate of it gets the same 422.
    """

    def __init__(self, message: str, *, rule_id: str | None = None):
        self.message = message
        self.rule_id = rule_id
        super().__init__(message)

    @property
    def code(self) -> str:
        return "COMPILATION_FAILED"


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

# Straight and curly quotes, and the Unicode dashes the desk may type.
_QUOTES = {
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "–": "-",
    "—": "-",
    "−": "-",
}


def _normalize(text: str) -> str:
    """Lower-case the text and fold its punctuation to a canonical form."""
    for source, target in _QUOTES.items():
        text = text.replace(source, target)

    text = text.lower()
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Keyword table (Rule Language Section 2)
# ---------------------------------------------------------------------------

# Published enum values that may be said in plain words.
_RAILS = ("npsb", "beftn", "rtgs", "internal")
_SEGMENTS = ("student", "salaried", "business", "elderly", "expat family", "general")
_AGE_BANDS = ("18-25", "26-35", "36-45", "46-59", "60+")
_ENTRY_MODES = ("online", "pos")
_VERDICTS = ("fraud", "legit")
_RESET_METHODS = ("sms_otp", "call_center")

#: Event types, as the desk may say them.
_EVENT_TYPE_PHRASES: dict[str, str] = {
    "a transfer": "TRANSFER",
    "transfers": "TRANSFER",
    "an mfs cash-out": "MFS_CASHOUT",
    "mfs cash-outs": "MFS_CASHOUT",
    "a card payment": "CARD_TXN",
    "card payments": "CARD_TXN",
    "a bill payment": "BILL_PAY",
    "bill payments": "BILL_PAY",
    "a login": "LOGIN",
    "logins": "LOGIN",
    "a password reset": "PASSWORD_RESET",
    "password resets": "PASSWORD_RESET",
    "a sim swap": "SIM_SWAP",
    "sim swaps": "SIM_SWAP",
    "a device change": "DEVICE_CHANGE",
    "device changes": "DEVICE_CHANGE",
    "a beneficiary add": "BENEFICIARY_ADD",
    "a salary credit": "SALARY_CREDIT",
    "an incoming remittance": "REMITTANCE_IN",
    "an analyst verdict": "ANALYST_VERDICT",
}

#: Event fields, as the desk may say them.
_EVENT_FIELDS: dict[str, str] = {
    "the event type": "event.type",
    "the amount": "event.amount",
    "the account id": "event.account_id",
    "the customer id": "event.customer.id",
    "the customer's segment": "event.customer.segment",
    "the customer's age band": "event.customer.age_band",
    "the customer's account age in days": "event.customer.account_age_days",
    "the account age in days": "event.customer.account_age_days",
    "the days since the account was opened": "event.customer.account_age_days",
    "the days since the customer was last active": "event.customer.last_active_days",
    "the customer's last active days": "event.customer.last_active_days",
    "the average monthly outgoing amount": "event.customer.avg_monthly_out",
    "the customer's average monthly outgoing amount": (
        "event.customer.avg_monthly_out"
    ),
    "the customer's home geo": "event.customer.home_geo",
    "the home geo": "event.customer.home_geo",
    "the geo": "event.geo",
    "the device id": "event.device_id",
    "the rail": "event.rail",
    "the memo": "event.memo",
    "the payee's account id": "event.counterparty.account_id",
    "the counterparty's account id": "event.counterparty.account_id",
    "the payee's bank": "event.counterparty.bank",
    "the counterparty's bank": "event.counterparty.bank",
    "the payee's name": "event.counterparty.name",
    "the counterparty's name": "event.counterparty.name",
    "the payee's first seen date": "event.counterparty.first_seen",
    "the counterparty's first seen date": "event.counterparty.first_seen",
    "the agent id": "event.agent_id",
    "the card id": "event.card_id",
    "the merchant id": "event.merchant.id",
    "the merchant's category": "event.merchant.category",
    "the merchant category": "event.merchant.category",
    "the merchant's country": "event.merchant.country",
    "the merchant country": "event.merchant.country",
    "the entry mode": "event.entry_mode",
    "the biller category": "event.biller_category",
    "the source": "event.source",
    "the source country": "event.source_country",
    "the login succeeded": "event.success",
    "whether the login succeeded": "event.success",
    "the old device id": "event.old_device_id",
    "the new device id": "event.new_device_id",
    "the reset method": "event.method",
    "the password reset method": "event.method",
    "the beneficiary's account id": "event.beneficiary.account_id",
    "the saved payee's account id": "event.beneficiary.account_id",
    "the beneficiary's bank": "event.beneficiary.bank",
    "the saved payee's bank": "event.beneficiary.bank",
    "the beneficiary's name": "event.beneficiary.name",
    "the saved payee's name": "event.beneficiary.name",
    "the ref seq": "event.ref_seq",
    "the verdict": "event.verdict",
}

#: Built-in facts (Section 1.5).
_BUILT_IN_FACTS: dict[str, str] = {
    "the available balance": "account.balance",
    "the account balance": "account.balance",
    "the hour": "txn.hour",
    "whether the geo is home": "txn.geo_is_home",
    "the geo is home": "txn.geo_is_home",
    "the amount as a percentage of the monthly average": (
        "txn.amount_pct_of_monthly_avg"
    ),
    "the payee is new": "counterparty.is_new",
    "whether the payee is new": "counterparty.is_new",
    "the days since the payee was first paid": "counterparty.first_seen_days",
    "whether the payee is a confirmed fraudster": "counterparty.confirmed_fraud",
    "the minutes since the payee was added": "counterparty.mins_since_beneficiary_add",
}

#: Features (Section 2) whose window the desk always says.
_FIXED_FEATURES: dict[str, str] = {
    "the number of different agents": "f.agents_90m",
    "the number of bill payments": "f.bills_20m",
    "the number of card payments in the last 30 minutes": "f.card_30m",
    "the number of card payments in the last 5 minutes": "f.card_cnt_5m",
    "the number of card payments in the last 10 minutes": "f.card_count_10m",
    "the largest card payment in the last 120 minutes": "f.card_max_120m",
    "the largest card payment in the last 30 minutes": "f.card_max_30m",
    "the number of card payments in the last 15 minutes": "f.card_txn_15m",
    "the number of mfs cash-outs in the last 60 minutes": "f.cash_count_60m",
    "the largest mfs cash-out in the last 45 minutes": "f.cash_max_45m",
    "the number of mfs cash-outs in the last 10 minutes": "f.cashouts_10m",
    "the number of different senders in the last 30 minutes": "f.cp_senders_30m",
    "the sum of the amounts of the same customer": "f.cust_amt_60m",
    "the number of large transactions in the last 60 minutes": "f.dev_big_60m",
    "the number of failed logins on the same device": "f.dev_fail_30m",
    "the number of different customers on the same device": "f.dev_people_60m",
    "the number of different devices in the last 60 minutes": "f.devices_60m",
    "the number of failed logins in the last 25 minutes": "f.failed_25m",
    "the memo of the last transfer": "f.last_memo",
    "the memo of the last outgoing payment": "f.last_out_memo",
    "the method of the last password reset": "f.last_reset_method",
    "the minutes since the last device change": "f.mins_since_device_change",
    "the minutes since the last failed login": "f.mins_since_fail",
    "the minutes since the last successful login": "f.mins_since_login",
    "the minutes since the last outgoing payment": "f.mins_since_out",
    "the minutes since the last password reset": "f.mins_since_reset",
    "the minutes since the last sim swap": "f.mins_since_sim_swap",
    "the new device id of the last device change": "f.new_device",
    "the number of outgoing payments in the last 60 minutes": "f.out_cnt_60m",
    "the sum of the amounts to new payees": "f.out_new_sum_90m",
    "the sum of the outgoing amounts including this one": "f.out_sum_30m_inc",
    "the number of different payers in the last 60 minutes": "f.payers_60m",
    "the number of different senders in the last 15 minutes": "f.senders_15m",
    "the number of different senders in the last 60 minutes": "f.senders_to_cp_60m",
    "the number of small card payments in the last 10 minutes": "f.small_card_10m",
    "the largest transfer in the last 60 minutes": "f.tr_max_60m",
}

#: Features whose window the desk says as a number, and the windows that
#: exist for them (Section 2: "N is 10, 15, 20, 25 or 30; no other window is
#: defined").
_WINDOWED_FEATURES: dict[str, tuple[int, ...]] = {
    "failed_logins": (20, 30, 45, 60),
    "out_count": (10, 15, 20, 25, 30),
    "out_sum": (15, 30, 60, 90),
}

#: The spoken shape of a windowed feature, with the number left open.
_WINDOWED_SHAPES: dict[str, str] = {
    "failed_logins": "the number of failed logins",
    "out_count": "the number of outgoing payments",
    "out_sum": "the sum of the outgoing amounts",
}

#: Every keyword the compiler may emit.
KNOWN_KEYWORDS: set[str] = (
    set(_EVENT_FIELDS.values())
    | set(_BUILT_IN_FACTS.values())
    | set(_FIXED_FEATURES.values())
    | {f"f.{name}_{window}m" for name, windows in _WINDOWED_FEATURES.items()
       for window in windows}
)

#: Keywords that hold a boolean. A clause that names one of them without a
#: comparison of its own is the fact being true.
_BOOLEAN_FACTS: set[str] = {
    "counterparty.is_new",
    "counterparty.confirmed_fraud",
    "txn.geo_is_home",
    "event.success",
}


# ---------------------------------------------------------------------------
# Phrase lexicon
# ---------------------------------------------------------------------------

#: Spoken phrases that name a fact.
_FACT_PHRASES: dict[str, str] = {
    **_EVENT_FIELDS,
    **_BUILT_IN_FACTS,
    **_FIXED_FEATURES,
}

#: Clause-level patterns the desk uses for the keywords whose meaning is a
#: stretch of time or a count of events.
#:
#: Section 1.7 links a phrase to a keyword by "enclosing detail that exactly
#: one keyword of the table fits", so these patterns span the whole clause
#: rather than a noun phrase. Each pattern is a regular expression whose
#: groups, if any, capture the numbers the comparison needs.
#:
#: A pattern may end with an optional boundary phrase ("or less", "or more",
#: "at least N", ...). The boundary is captured in the ``bound`` group
#: together with its number so that the comparison can be read off the clause
#: without splitting it apart first.
_CLAUSE_PATTERNS: list[tuple[str, str]] = [
    # counterparty.is_new
    (
        (r"(?:it'?s |this is |it is )?a transfer to a payee "
        r"(?:they|he|she|this customer|the customer|customers?) "
        r"(?:has |have )?never paid before"),
        "counterparty.is_new",
    ),
    (
        r"the payee is new",
        "counterparty.is_new",
    ),
    # event.amount
    #
    # The desk may put the number before the boundary word ("50000 Taka or
    # more") or after it ("at least 50000 Taka"), so the clause is matched
    # either way round.
    (
        (r"the amount is (?P<value>\d+) taka"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than|larger than|smaller than"
        r"|above|below|under|over|up to))?"),
        "event.amount",
    ),
    (
        (r"the amount is (?P<bound>at least|no more than|not more than|less than"
        r"|fewer than|more than|greater than|larger than|smaller than) "
        r"(?P<value>\d+) taka"),
        "event.amount",
    ),
    # f.mins_since_sim_swap
    (
        (r"(?:the )?(?:customer'?s?|their) (?:latest )?sim"
        r"(?: swap|swapped)?(?: was|were)?(?: swapped|swap)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_sim_swap",
    ),
    # f.mins_since_login
    (
        (r"(?:the )?(?:customer'?s?|their) (?:latest )?login"
        r"(?: logged in)?(?: was|were)?(?: logged in)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_login",
    ),
    # f.mins_since_fail
    (
        (r"(?:the )?(?:customer'?s?|their) (?:latest )?failed login"
        r"(?: failed)?(?: was|were)?(?: failed)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_fail",
    ),
    # f.mins_since_reset
    (
        (r"(?:the )?(?:customer'?s?|their) (?:latest )?password reset"
        r"(?: was|were)?(?: reset)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_reset",
    ),
    # f.mins_since_device_change
    (
        (r"(?:the )?(?:customer'?s?|their) (?:latest )?device change"
        r"(?: was|were)?(?: changed)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_device_change",
    ),
    # f.mins_since_out
    (
        (r"(?:the )?(?:customer'?s?|their|account'?s?) (?:latest )?outgoing payment"
        r"(?: was|were)?(?: made|sent)?"
        r"(?: happened)? (?P<mins>\d+) minutes? ago"
        r"(?: (?P<bound>or less|or more|at least|no more than|not more than"
        r"|less than|fewer than|more than|greater than))?"),
        "f.mins_since_out",
    ),
    # The "minutes since ..." features, compared the other way round: the
    # desk names the feature and then gives the number, as in "the minutes
    # since the last outgoing payment is 10 minutes or less". The clause is
    # lifted out whole, so that its "or less" is not read as a choice.
    *[
        (
            (
                r"the minutes since " + phrase
                + r" (?:is |was |are |were )?"
                + r"(?P<mins>\d+) minutes?(?: ago)?"
                + r"(?: (?P<bound>or less|or more|at least|no more than"
                + r"|not more than|less than|fewer than|more than|greater than))?"
            ),
            keyword,
        )
        for phrase, keyword in (
            ("the last sim swap", "f.mins_since_sim_swap"),
            ("the last successful login", "f.mins_since_login"),
            ("the last failed login", "f.mins_since_fail"),
            ("the last password reset", "f.mins_since_reset"),
            ("the last device change", "f.mins_since_device_change"),
            ("the last outgoing payment", "f.mins_since_out"),
        )
    ],
    # f.failed_logins_{N}m
    (
        (r"the (?:customer'?s?|their) (?:has )?failed to log in (?P<count>\d+) or more "
        r"times? in the (?P<mins>\d+) minutes? before this (?:event|one)"),
        "failed_logins",
    ),
    (
        (r"the (?:customer'?s?|their) (?:has )?failed to log in (?P<count>\d+) or fewer "
        r"times? in the (?P<mins>\d+) minutes? before this (?:event|one)"),
        "failed_logins",
    ),
    (
        r"the number of failed logins(?:\s+in the last (?P<mins>\d+) minutes)?",
        "failed_logins",
    ),
    # f.out_count_{N}m
    (
        (r"(?:the |this )?(?:account|customer|they|it) (?:has )?(?:already )?"
        r"(?:sent|made)(?: (?P<count>\d+) or (?:more|less))? "
        r"outgoing payments?"
        r"(?: \([^()]*\))?"
        r"(?: in the (?P<mins>\d+) minutes? before this (?:event|one))?"),
        "out_count",
    ),
    (
        (r"(?:the |this )?(?:account|customer|they|it) (?:has )?(?:already )?"
        r"(?:sent|made) at least (?P<count>\d+) outgoing payments?"
        r"(?: \([^()]*\))?"
        r"(?: in the (?P<mins>\d+) minutes? before this (?:event|one))?"),
        "out_count",
    ),
    (
        r"the number of outgoing payments(?:\s+in the last (?P<mins>\d+) minutes)?",
        "out_count",
    ),
    # f.out_sum_{N}m
    (
        r"the sum of the outgoing amounts?(?:\s+in the last (?P<mins>\d+) minutes)?",
        "out_sum",
    ),
]

#: Words that introduce a comparison boundary, and the operator each gives.
#:
#: Section 1.7: ``gte`` is "X or more" / "at least X"; ``lte`` is "X or less" /
#: "no more than X"; ``gt`` is "more than X"; ``lt`` is "less than X".
_BOUNDARY_WORDS: list[tuple[str, str]] = [
    ("at least", "gte"),
    ("no more than", "lte"),
    ("no fewer than", "gte"),
    ("not more than", "lte"),
    ("not less than", "gte"),
    ("or more", "gte"),
    ("or less", "lte"),
    ("or fewer", "lte"),
    ("or greater", "gte"),
    ("more than", "gt"),
    ("less than", "lt"),
    ("fewer than", "lt"),
    ("greater than", "gt"),
    ("larger than", "gt"),
    ("smaller than", "lt"),
]

#: Boundary wording that Section 1.7 forbids.
#:
#: Section 1.7, Boundaries row: "Never 'over', 'under', 'above', 'below',
#: 'up to', 'within', 'between', 'around', 'about', or anything vague."
#:
#: These words are not read as a comparison at all. A rule that uses one was
#: not written in the rule language, so it fails to compile rather than being
#: read as the nearest published boundary.
_FORBIDDEN_BOUNDARIES: tuple[str, ...] = (
    "over",
    "under",
    "above",
    "below",
    "up to",
    "within",
    "between",
    "around",
    "about",
)

#: Words that Section 1.7 forbids outright.
#:
#: Section 1.7, Not and missing row: "'Unless' is never used." Section 1.7
#: also says that "the words 'stop', 'block', 'reject', 'flag' and 'allow' are
#: never used for an outcome".
#:
#: Like a forbidden boundary word, these are not read as part of a value: a
#: rule that uses one fails to compile.
_FORBIDDEN_WORDS: tuple[str, ...] = (
    "unless",
    "stop",
    "block",
    "reject",
    "flag",
    "allow",
)

#: Words that negate an equality.
_NEGATION_WORDS = (
    "is not equal to",
    "is something other than",
    "does not equal",
    "is not",
)

#: Words that open a list membership test.
_LIST_WORDS = ("is one of", "is none of")

#: Words that open a substring test.
_CONTAINS_WORDS = ("contains any of these", "contains any of")

#: Words that introduce the one group the desk negates.
_NOT_PHRASES = ("it is not the case that", "not the case that")

#: Grouping words. Each yields a nested condition of the given kind.
_GROUP_OPENERS: list[tuple[str, str]] = [
    ("both ", "all"),
    ("either ", "any"),
    ("all of these:", "all"),
    ("any one of these:", "any"),
]

#: A spoken list: "three things: ...", "two conditions: ...". The number of
#: things named is only a way of speaking; the list itself is a group of
#: "all".
_SPOKEN_LIST = re.compile(
    r"^(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+) "
    r"(?:things|conditions|points|items|reasons):\s*"
)

#: Words that introduce the condition when the desk says the outcome first.
_CONDITION_OPENERS = (
    " when ",
    " if ",
    " come together: ",
    " come together ",
)

#: Outcome words (Section 1.7).
_DECISION_WORDS: list[tuple[str, str]] = [
    ("approve it", "APPROVE"),
    ("approve", "APPROVE"),
    ("hold it for the analysts", "HOLD"),
    ("hold it", "HOLD"),
    ("hold", "HOLD"),
    ("decline it", "DECLINE"),
    ("decline", "DECLINE"),
]

_REASON_WORDS: list[tuple[str, str]] = [
    ("as an account takeover", "ACCOUNT_TAKEOVER"),
    ("as mule activity", "MULE_ACTIVITY"),
    ("as a social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    ("as card testing", "CARD_TESTING"),
    ("as a dormant reactivation", "DORMANT_REACTIVATION"),
    ("with no fraud reason", "NONE"),
]

_FREEZE_WORDS = ("freeze the account",)
_STOP_WORDS = ("don't check any further rules", "do not check any further rules")
_CONTINUE_WORDS = ("keep checking the rest",)

#: Words that carry no meaning of their own and may join two clauses.
#:
#: Ordered longest first, so that "on top of both of those" is stripped
#: before "on top of that" would be tried.
_NOISE_WORDS = (
    "on top of both of those ",
    "on top of that ",
    "in addition to that ",
    "in addition to those ",
    "once that matches, ",
    "once that matches ",
    "come together: ",
    "come together ",
    "both of those ",
    "all of those ",
    "and also ",
    "as well as ",
    "if ",
    "when ",
    "then ",
    "that ",
    "also ",
    "it is ",
    "it's ",
    "this is ",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r"-?\d+")
_QUOTED = re.compile(r'"[^"]*"')


def _strip_quoted(text: str) -> tuple[str, list[str]]:
    """Replace quoted open-text values with placeholders.

    Section 1.7: open text values (memo words, names, places, merchant or
    biller categories, reset methods) are said in double quotes, exactly as
    written. Their content must never be interpreted as rule vocabulary.
    """
    values: list[str] = []

    def take(match: re.Match[str]) -> str:
        values.append(match.group(0)[1:-1])
        return f" \x00quoted{len(values) - 1}\x00 "

    return _QUOTED.sub(take, text), values


def _is_word_boundary(text: str, start: int, end: int) -> bool:
    """True when the span does not sit inside a word."""
    before = text[start - 1] if start else " "
    after = text[end] if end < len(text) else " "
    return not before.isalnum() and not after.isalnum()


def _contains_word(text: str, word: str) -> bool:
    """True when the text names the word, and not a word that contains it."""
    index = 0

    while True:
        index = text.find(word, index)

        if index == -1:
            return False

        if _is_word_boundary(text, index, index + len(word)):
            return True

        index += 1


def _find_outcome_word(text: str, phrase: str) -> int | None:
    """Find a phrase at a word boundary."""
    index = 0

    while True:
        index = text.find(phrase, index)
        if index == -1:
            return None

        if _is_word_boundary(text, index, index + len(phrase)):
            return index

        index += 1


# ---------------------------------------------------------------------------
# The parser
# ---------------------------------------------------------------------------


class _Parser:
    """Parse one rule text into its condition tree and outcome."""

    def __init__(self, text: str):
        self.raw = text
        # The quoted values are taken out before the text is folded, so that
        # an open text value keeps the capitalisation it was written with.
        folded, self.quoted = _strip_quoted(text)
        self.text = _normalize(folded)

    def fail(self, message: str) -> CompilationError:
        return CompilationError(message)

    # -- entry point ------------------------------------------------------

    def parse(self) -> dict[str, Any]:
        text = self.text

        self._reject_forbidden_wording(text)

        # The stop flag is always said, wherever the desk says it.
        text, stop = self._take_stop(text)

        outcome_text, condition_text = self._split_outcome(text)

        decision, reason, freeze = self._parse_outcome(outcome_text)

        if stop is None:
            stop = self._parse_stop(outcome_text)

        when = _ConditionParser(self).parse(condition_text)

        return {
            "when": when,
            "then": {"decision": decision, "reason": reason, "freeze": freeze},
            "stop": stop,
        }

    def _reject_forbidden_wording(self, text: str) -> None:
        """Reject the wording Section 1.7 says is never used.

        Section 1.7's Boundaries row forbids "over", "under", "above",
        "below", "up to", "within", "between", "around" and "about", and its
        Not and missing row says that "unless" is never used. Section 1.7
        also forbids "stop", "block", "reject", "flag" and "allow" as outcome
        words.

        These words are not read as a comparison or as part of a value. A
        rule that uses one was not written in the rule language, so it fails
        to compile (Section 1.8) rather than being read as the nearest
        published wording.

        The check runs on the folded text, in which the quoted open-text
        values have already been replaced by placeholders: a memo word that
        happens to be "reject" is a value, not rule vocabulary.
        """
        for word in _FORBIDDEN_BOUNDARIES:
            if _contains_word(text, word):
                raise self.fail(f"{word!r} is never used as a boundary")

        for word in _FORBIDDEN_WORDS:
            if _contains_word(text, word):
                raise self.fail(f"{word!r} is never used")

    def _take_stop(self, text: str) -> tuple[str, bool | None]:
        """Remove the stop flag from the text and return it.

        The desk may say the flag inside the outcome ("..., and don't check any
        further rules") or after the condition ("Once that matches, don't check
        any further rules").
        """
        stop: bool | None = None

        for phrase, value in (
            *((word, True) for word in _STOP_WORDS),
            *((word, False) for word in _CONTINUE_WORDS),
        ):
            index = text.find(phrase)
            if index == -1:
                continue

            if stop is not None and stop != value:
                raise self.fail("the rule says two different stop flags")

            stop = value
            text = text[:index] + text[index + len(phrase):]

            # Removing the flag may leave a dangling connective behind it
            # ("..., and keep checking the rest" leaves "... and").
            text = re.sub(r"[\s,.]*\b(?:and|or|then)\b[\s,.]*$", " ", text)

        return text, stop

    def _parse_stop(self, text: str) -> bool:
        """Read the stop flag out of the outcome text."""
        for word in _STOP_WORDS:
            if word in text:
                return True

        for word in _CONTINUE_WORDS:
            if word in text:
                return False

        # Section 1.7: stop is always said.
        raise self.fail("the rule does not say whether to stop")

    # -- outcome ----------------------------------------------------------

    def _split_outcome(self, text: str) -> tuple[str, str]:
        """Split the text into its condition part and its outcome part.

        The outcome is always said completely, and the decision word may come
        before the condition ("Decline it ... when ...") or after it ("If ...,
        then decline it ...").
        """
        positions = []

        for phrase, _ in _DECISION_WORDS:
            index = _find_outcome_word(text, phrase)
            if index is not None:
                positions.append((index, phrase))

        if not positions:
            raise self.fail("the rule has no outcome")

        positions.sort()
        index, phrase = positions[0]

        head = text[:index]
        tail = text[index:]

        # The decision word belongs to the outcome. If it opens the text, the
        # condition follows it; otherwise the condition precedes it.
        if len(head.strip()) == 0 or _is_noise(head):
            outcome_text, condition_text = self._split_leading_outcome(tail)
        else:
            outcome_text = tail
            condition_text = head

        # The connective that introduces the outcome ("then", "and then")
        # belongs to neither side.
        condition_text = re.sub(r"[\s,]*\b(?:and\s+then|then)\s*$", "", condition_text)

        return outcome_text, condition_text

    def _split_leading_outcome(self, text: str) -> tuple[str, str]:
        """Split a text that opens with its outcome.

        The desk may say the outcome first and the condition after it: "Decline
        it as an account takeover and freeze the account when three things
        come together: ...". The condition begins at the connective that
        introduces it.
        """
        for phrase in _CONDITION_OPENERS:
            index = text.find(phrase)
            if index == -1:
                continue

            outcome_text = text[:index]
            condition_text = text[index:]

            if _is_noise(outcome_text):
                continue

            return outcome_text, condition_text

        return text, ""

    def _parse_outcome(self, text: str) -> tuple[str, str, bool]:
        decision: str | None = None
        reason: str | None = None
        freeze = False
        residue = text

        for phrase, code in _DECISION_WORDS:
            if _find_outcome_word(text, phrase) is None:
                continue

            if decision is not None and decision != code:
                raise self.fail("the rule says two different decisions")

            decision = code
            residue = residue.replace(phrase, " ")

        for phrase, code in _REASON_WORDS:
            if phrase in text:
                if reason is not None and reason != code:
                    raise self.fail("the rule says two different reasons")
                reason = code
                residue = residue.replace(phrase, " ")

        for phrase in _FREEZE_WORDS:
            if phrase in text:
                freeze = True
                residue = residue.replace(phrase, " ")

        if decision is None:
            raise self.fail("the rule has no decision")
        if reason is None:
            raise self.fail("the rule has no reason")

        # Section 1.7's "nothing extra": the outcome says a decision, a
        # reason, the freeze flag and the stop flag, and nothing else. A word
        # the compiler does not know means the rule was not read faithfully.
        if not _is_empty_residue(residue):
            raise self.fail(f"cannot read the outcome from {text.strip()!r}")

        return decision, reason, freeze


def _is_noise(text: str) -> bool:
    """True when a piece of text carries no condition of its own."""
    stripped = text.strip()

    for word in _NOISE_WORDS:
        if stripped.startswith(word):
            stripped = stripped[len(word):].strip()

    return stripped == ""


def _is_empty_residue(text: str) -> bool:
    """True when nothing but connectives and punctuation is left.

    Used to check the outcome: once the decision, the reason and the freeze
    flag have been taken out, the rest must be empty. Section 1.7's "nothing
    extra" is a promise the compiler keeps.
    """
    residue = text.strip(" ,;:.")

    for word in _NOISE_WORDS:
        residue = residue.replace(word, " ")

    residue = re.sub(r"\b(?:and|or|then|also|with)\b", " ", residue)

    return residue.strip(" ,;:.") == ""


def _flatten(condition: dict[str, Any]) -> dict[str, Any]:
    """Flatten nested groups of the same kind.

    Section 1.3 allows a group to hold another group, but a group of "all"
    inside a group of "all" says exactly what one flat group of "all" says.
    The desk's spoken list ("three things come together: A, B and C") often
    produces such a pair, and the published example of Section 1.1 is flat, so
    the compiler emits the flat form.

    Only groups of the *same* kind are merged. An "all" inside an "any" is
    left alone, because merging it would change the meaning of the rule.
    """
    if "all" in condition:
        children = [_flatten(child) for child in condition["all"]]
        flat: list[dict[str, Any]] = []

        for child in children:
            if set(child) == {"all"}:
                flat.extend(child["all"])
            else:
                flat.append(child)

        return {"all": flat}

    if "any" in condition:
        return {"any": [_flatten(child) for child in condition["any"]]}

    if "not" in condition:
        return {"not": _flatten(condition["not"])}

    return condition


# ---------------------------------------------------------------------------
# Condition parsing
# ---------------------------------------------------------------------------


class _ConditionParser:
    """Assemble the condition tree of one rule text."""

    def __init__(self, owner: _Parser):
        self.owner = owner
        self.clauses: dict[str, dict[str, Any]] = {}

    def fail(self, message: str) -> CompilationError:
        return self.owner.fail(message)

    def parse(self, text: str) -> dict[str, Any]:
        text = text.strip()

        if not text:
            raise self.fail("the rule has no condition")

        # The desk may open the condition with a connective that carries no
        # meaning of its own.
        for word in ("if ", "when ", "then ", "and ", "or "):
            if text.startswith(word):
                text = text[len(word):].lstrip()
                break

        for phrase in _NOT_PHRASES:
            if text.startswith(phrase):
                inner = text[len(phrase):].strip()
                return {"not": self.parse(inner)}

        # Lift the clauses out before the structure is read, so that a clause
        # is never torn apart by its own "and" or "or".
        text = self._extract_clauses(text)

        return _flatten(self._parse_group(text))

    # -- clauses ----------------------------------------------------------

    def _extract_clauses(self, text: str) -> str:
        """Replace every matched clause with an opaque placeholder.

        A clause is a stretch of text the desk says in one breath, such as
        "the customer's SIM was swapped 60 minutes ago or less". Splitting
        such a clause on its "and" or "or" would tear it apart, so the clause
        is lifted out first and put back once the surrounding structure has
        been read.
        """
        matches: list[tuple[int, int, dict[str, Any]]] = []

        # The desk may open the condition with a connective that carries no
        # meaning of its own.
        for word in ("if ", "when ", "then ", "and ", "or "):
            if text.startswith(word):
                text = text[len(word):].lstrip()
                break

        for pattern, keyword in _CLAUSE_PATTERNS:
            for match in re.finditer(pattern, text):
                start = match.start()
                end = match.end()

                if not _is_word_boundary(text, start, end):
                    continue

                if any(start < other_end and other_start < end
                       for other_start, other_end, _ in matches):
                    continue

                matches.append((start, end, self._build_clause(keyword, match)))

        if not matches:
            return text

        matches.sort()

        pieces: list[str] = []
        cursor = 0

        for start, end, clause in matches:
            pieces.append(text[cursor:start])
            token = f"\x00clause{len(self.clauses)}\x00"
            self.clauses[token] = clause
            pieces.append(f" {token} ")
            cursor = end

        pieces.append(text[cursor:])

        return "".join(pieces)

    def _build_clause(self, keyword: str, match: re.Match[str]) -> dict[str, Any]:
        """Build the condition of one matched clause."""
        groups = match.groupdict()
        fact = keyword
        minutes = int(groups["mins"]) if groups.get("mins") is not None else None

        if keyword in _WINDOWED_FEATURES:
            if minutes is None:
                raise self.fail(f"{keyword} needs a window")
            if minutes not in _WINDOWED_FEATURES[keyword]:
                raise self.fail(f"{minutes} is not a window of {keyword}")
            fact = f"f.{keyword}_{minutes}m"

        bound = groups.get("bound")
        text = match.group(0)

        if groups.get("count") is not None:
            value = int(groups["count"])
            operator = "gte" if ("or more" in text or "at least" in text) else "lte"
            return {"fact": fact, "op": operator, "value": value}

        if groups.get("value") is not None:
            value = int(groups["value"])
            if bound:
                return {"fact": fact, "op": self._read_boundary(bound), "value": value}
            return {"fact": fact, "op": "eq", "value": value}

        # A clause that stands for a whole fact, with no comparison of its
        # own, is a boolean: the fact must be true.
        if minutes is None and not bound and keyword in _BOOLEAN_FACTS:
            return {"fact": fact, "op": "eq", "value": True}

        if bound:
            operator = self._read_boundary(bound)
            value = minutes
            if value is None:
                value = self._read_boundary_number(bound)
            return {"fact": fact, "op": operator, "value": value}

        # The clause names the fact and the number. With no boundary word the
        # sense is "no more than": "swapped 60 minutes ago" reads as "60
        # minutes ago or less".
        if minutes is None:
            raise self.fail(f"cannot read a value from {text!r}")

        return {"fact": fact, "op": "lte", "value": minutes}

    def _read_boundary_number(self, bound: str) -> int:
        """Read the number a boundary phrase carries, if it carries one."""
        numbers = _NUMBER.findall(bound)
        if not numbers:
            raise self.fail(f"cannot read a number from {bound!r}")
        return int(numbers[-1])

    def _read_boundary(self, bound: str) -> str:
        """Read a boundary phrase into its operator."""
        for phrase, operator in _BOUNDARY_WORDS:
            if bound.startswith(phrase):
                return operator

        raise self.fail(f"cannot read a boundary from {bound!r}")

    # -- grouping ---------------------------------------------------------

    def _parse_group(self, text: str) -> dict[str, Any]:
        text = self._strip_noise(text)

        listed = self._parse_list_of_things(text)
        if listed is not None:
            return listed

        grouped = self._parse_opener(text)
        if grouped is not None:
            return grouped

        return self._parse_sequence(text)

    def _strip_noise(self, text: str) -> str:
        """Remove the connectives that carry no meaning of their own.

        Section 1.7's "nothing extra": a phrase such as "on top of both of
        those" adds no condition, so it is dropped before the structure is
        read.
        """
        text = text.strip()

        for word in _NOISE_WORDS:
            text = text.replace(word, " ")

        # A sentence break carries no condition either.
        text = re.sub(r"\s*\.\s*", " ", text)

        return re.sub(r"\s+", " ", text).strip(" ,;:")

    def _parse_list_of_things(self, text: str) -> dict[str, Any] | None:
        match = re.match(
            r"^(?:\d+|two|three|four|five|a|an)\s+things?"
            r"(?:\s+come\s+together)?\s*:\s*(.*)$",
            text,
            re.DOTALL,
        )
        if match is None:
            # The desk may say the list without the colon.
            match = re.match(
                r"^(?:\d+|two|three|four|five|a|an)\s+things?\b(.*)$",
                text,
                re.DOTALL,
            )
            if match is None:
                return None

        parts = self._split_on_and(match.group(1))

        if len(parts) == 1:
            return self._parse_leaf_or_group(parts[0])

        return {"all": [self._parse_leaf_or_group(part) for part in parts]}

    def _parse_opener(self, text: str) -> dict[str, Any] | None:
        for phrase, kind in _GROUP_OPENERS:
            if not text.startswith(phrase):
                continue

            inner = text[len(phrase):].strip()

            parts = self._split_group_members(inner, kind)

            return {
                kind: [self._parse_leaf_or_group(part) for part in parts]
            }

        return None

    def _parse_leaf_or_group(self, text: str) -> dict[str, Any]:
        text = self._strip_noise(text)

        spoken = _SPOKEN_LIST.match(text)

        if spoken is not None:
            inner = text[spoken.end():].strip()
            parts = self._split_group_members(inner, "all")
            return {"all": [self._parse_leaf_or_group(p) for p in parts]}

        for phrase, kind in _GROUP_OPENERS:
            if text.startswith(phrase):
                inner = text[len(phrase):].strip()
                parts = self._split_group_members(inner, kind)
                return {
                    kind: [self._parse_leaf_or_group(part) for part in parts]
                }

        return self._parse_sequence(text)

    def _split_any_members(self, text: str) -> list[str]:
        """Split the members of an "any" group.

        Section 1.7: the members of an "any" group are said with "either ...
        or ...". The desk may also simply list them ("any one of these: A, B
        and C"), which is a plain enumeration rather than a group of "all".
        """
        parts = self._split_top_level(text, " or ")

        if len(parts) > 1:
            return parts

        listed = self._split_top_level(text, ",")

        if len(listed) > 1:
            return listed

        return self._split_on_and(text)

    def _split_group_members(self, text: str, kind: str) -> list[str]:
        """Split the members of a group.

        Section 1.7: a group is said either as "both ... and ..." / "either
        ... or ...", or as a list ("all of these: A, B and C", or a spoken
        list such as "three things: A, B and C"). The members of an "all"
        group may therefore also be enumerated with commas.
        """
        if kind == "any":
            return self._split_any_members(text)

        parts = self._split_top_level(text, " and ")

        if len(parts) > 1:
            return parts

        listed = self._split_top_level(text, ",")

        if len(listed) > 1:
            return listed

        return self._split_on_and(text)

    # -- sequences --------------------------------------------------------

    def _split_on_and(self, text: str) -> list[str]:
        parts = self._split_top_level(text, " and ")
        if len(parts) == 1:
            raise self.fail("expected 'and'")
        return parts

    def _split_on_or(self, text: str) -> list[str]:
        parts = self._split_top_level(text, " or ")
        if len(parts) == 1:
            raise self.fail("expected 'or'")
        return parts

    def _split_top_level(self, text: str, separator: str) -> list[str]:
        """Split on a separator that is not inside brackets or quotes."""
        parts: list[str] = []
        depth = 0
        current: list[str] = []
        index = 0

        while index < len(text):
            char = text[index]

            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1

            if depth == 0 and text.startswith(separator, index):
                parts.append("".join(current))
                current = []
                index += len(separator)
                continue

            current.append(char)
            index += 1

        parts.append("".join(current))

        return [part.strip() for part in parts if part.strip()]

    def _parse_sequence(self, text: str) -> dict[str, Any]:
        text = self._strip_noise(text)

        and_parts = self._split_top_level(text, " and ")

        if len(and_parts) > 1:
            return {"all": [self._parse_leaf_or_group(part) for part in and_parts]}

        or_parts = self._split_top_level(text, " or ")

        if len(or_parts) > 1:
            return {"any": [self._parse_leaf_or_group(part) for part in or_parts]}

        return self._parse_leaf(text)

    # -- leaves -----------------------------------------------------------

    def _parse_leaf(self, text: str) -> dict[str, Any]:
        text = text.strip()

        if not text:
            raise self.fail("empty condition")

        for phrase in _NOT_PHRASES:
            if text.startswith(phrase):
                inner = text[len(phrase):].strip()
                return {"not": self._parse_group(inner)}

        # A lifted clause is already a whole condition.
        clause = self._take_clause(text)
        if clause is not None:
            return clause

        fact, remainder = self._match_fact(text)
        if fact is None:
            raise self.fail(f"cannot read a fact from {text!r}")

        return self._parse_comparison(fact, remainder)

    def _take_clause(self, text: str) -> dict[str, Any] | None:
        """Resolve a lifted clause placeholder into its condition."""
        match = re.search(r"\x00clause(\d+)\x00", text)
        if match is None:
            return None

        clause = self.clauses[f"\x00clause{match.group(1)}\x00"]

        # A clause may still carry a leftover comparison around it.
        remainder = (text[:match.start()] + text[match.end():]).strip(" ,")

        if not remainder:
            return clause

        return {"all": [clause, self._parse_leaf(remainder)]}

    def _match_fact(self, text: str) -> tuple[str | None, str]:
        """Find the keyword a piece of text names, and return the rest."""
        candidates: list[tuple[int, int, str]] = []

        # A windowed feature: "the number of failed logins ... 45 minutes".
        for base, keyword in _WINDOWED_SHAPES.items():
            for match in re.finditer(re.escape(base), text):
                start = match.start()
                end = match.end()

                if not _is_word_boundary(text, start, end):
                    continue

                tail = text[end:]

                window_match = re.search(r"\bin the last (\d+) minutes?\b", tail)
                if window_match is None:
                    continue

                window = int(window_match.group(1))
                if window not in _WINDOWED_FEATURES[keyword]:
                    continue

                candidates.append(
                    (start, end + window_match.end(), f"f.{keyword}_{window}m")
                )

        # A fixed phrase.
        for phrase, keyword in _FACT_PHRASES.items():
            for match in re.finditer(re.escape(phrase), text):
                start = match.start()
                end = match.end()

                if not _is_word_boundary(text, start, end):
                    continue

                candidates.append((start, end, keyword))

        if not candidates:
            return None, text

        # Prefer the longest match, then the leftmost.
        candidates.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
        start, end, keyword = candidates[0]

        remainder = text[:start] + text[end:]
        return keyword, remainder

    def _parse_comparison(self, fact: str, text: str) -> dict[str, Any]:
        text = text.strip()

        if re.search(r"\bis missing\b", text):
            return {"fact": fact, "op": "is_missing"}

        for phrase in _LIST_WORDS:
            index = text.find(phrase)
            if index != -1:
                values = self._read_list(text[index + len(phrase):])
                operator = "in" if phrase == "is one of" else "not_in"
                return {"fact": fact, "op": operator, "value": values}

        for phrase in _CONTAINS_WORDS:
            index = text.find(phrase)
            if index != -1:
                values = self._read_list(text[index + len(phrase):])
                return {"fact": fact, "op": "contains_any", "value": values}

        for phrase in _NEGATION_WORDS:
            index = text.find(phrase)
            if index != -1:
                value = self._read_value(text[index + len(phrase):])
                return {"fact": fact, "op": "neq", "value": value}

        for phrase, operator in _BOUNDARY_WORDS:
            index = text.find(phrase)
            if index == -1:
                continue

            value = self._read_number(text[:index], text[index + len(phrase):])
            return {"fact": fact, "op": operator, "value": value}

        # The copula joins the fact to its value: "the rail is npsb". It is
        # dropped only here, so that the comparison words above still see it.
        text = re.sub(r"^is\s+", "", text).strip()

        value = self._read_value(text)
        return {"fact": fact, "op": "eq", "value": value}

    # -- values -----------------------------------------------------------

    def _read_list(self, text: str) -> list[Any]:
        """Read the values of a list, in order."""
        text = text.strip()

        if not text.startswith("[") or not text.endswith("]"):
            raise self.fail("a list must be written as [...]")

        inner = text[1:-1].strip()

        if not inner:
            return []

        return [self._read_scalar(part.strip()) for part in self._split_top_level(inner, ",")]

    def _read_value(self, text: str) -> Any:
        """Read the right-hand side of a comparison."""
        text = text.strip()

        if text.startswith("[") and text.endswith("]"):
            return self._read_list(text)

        return self._read_scalar(text)

    def _read_scalar(self, text: str) -> Any:
        """Read one scalar value: a number, a boolean, null, or a string."""
        text = text.strip()

        if not text:
            raise self.fail("missing value")

        # A quoted open-text value was set aside before the text was read, so
        # that its content was never taken for rule vocabulary. It is put
        # back here, exactly as it was written.
        quoted = re.fullmatch(r"\x00quoted(\d+)\x00", text)
        if quoted is not None:
            return self.owner.quoted[int(quoted.group(1))]

        if text.startswith('"') and text.endswith('"'):
            return text[1:-1]

        if text == "true":
            return True
        if text == "false":
            return False
        if text == "null":
            return None

        match = _NUMBER.fullmatch(text)
        if match:
            return int(match.group(0))

        if text in _RAILS:
            return text.upper()
        if text in _SEGMENTS:
            return text.upper().replace(" ", "_")
        if text in _AGE_BANDS:
            return text
        if text in _ENTRY_MODES:
            return text.upper()
        if text in _VERDICTS:
            return text.upper()
        if text in _RESET_METHODS:
            return text.upper()

        # "the number 1" / "the string 7009" name the type explicitly.
        number_match = re.fullmatch(r"the number (-?\d+)", text)
        if number_match:
            return int(number_match.group(1))

        string_match = re.fullmatch(r"the string (\S+)", text)
        if string_match:
            return string_match.group(1)

        if re.fullmatch(r"[a-z0-9_+\-'. ]+", text):
            return text

        raise self.fail(f"cannot read a value from {text!r}")

    def _read_number(self, before: str, after: str) -> int:
        """Read the number a boundary word compares against."""
        numbers = _NUMBER.findall(before)

        if not numbers:
            numbers = _NUMBER.findall(after)

        if not numbers:
            raise self.fail("a boundary comparison needs a number")

        return int(numbers[-1])


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

#: The compiled shape of one rule (Section 1.1).
CompiledRule = dict[str, Any]


def compile_rule(
    rule: dict[str, Any],
    *,
    rule_id: str | None = None,
) -> CompiledRule:
    """Compile one rule's English text into the exact rule structure.

    ``rule`` is the rule as it arrives from the grader: it carries an ``id``
    and its English ``text``. The returned rule is the compiled structure of
    Section 1.1: ``{"id", "when", "then", "stop"}``.
    """
    identifier = rule.get("id", rule_id)

    text = rule.get("text")
    if not isinstance(text, str) or not text.strip():
        raise CompilationError("the rule has no text", rule_id=identifier)

    try:
        parsed = _Parser(text).parse()
    except CompilationError as exc:
        raise CompilationError(exc.message, rule_id=identifier) from exc

    compiled: CompiledRule = {
        "id": identifier,
        "when": parsed["when"],
        "then": parsed["then"],
        "stop": parsed["stop"],
    }

    _validate(compiled)

    return compiled


def compile_ruleset(ruleset: dict[str, Any]) -> dict[str, Any]:
    """Compile every rule of a ruleset.

    The compiled ruleset keeps the incoming ``version`` and ``default``, and
    replaces each rule's text with its compiled structure.
    """
    if not isinstance(ruleset, dict):
        raise CompilationError("the ruleset is not an object")

    default = ruleset.get("default")
    if not isinstance(default, dict):
        raise CompilationError("the ruleset has no default")

    rules = ruleset.get("rules")
    if not isinstance(rules, list):
        raise CompilationError("the ruleset has no rules")

    compiled_rules = []

    for rule in rules:
        if not isinstance(rule, dict):
            raise CompilationError("a rule is not an object")

        compiled = compile_rule(rule)
        compiled["priority"] = rule.get("priority", 0)
        compiled["enabled"] = rule.get("enabled", True)
        compiled_rules.append(compiled)

    return {
        "version": ruleset.get("version"),
        "default": {
            "decision": default.get("decision", "APPROVE"),
            "reason": default.get("reason", "NONE"),
        },
        "rules": compiled_rules,
    }


def _validate(rule: CompiledRule) -> None:
    """Check the compiled rule against the keyword table."""
    from night_watch.engine.evaluator import collect_read_facts

    for fact in collect_read_facts(rule["when"]):
        if fact not in KNOWN_KEYWORDS:
            raise CompilationError(
                f"{fact} is not a keyword of the table",
                rule_id=rule.get("id"),
            )

    decision = rule["then"]["decision"]
    if decision not in {"APPROVE", "HOLD", "DECLINE"}:
        raise CompilationError(
            f"{decision} is not a decision",
            rule_id=rule.get("id"),
        )

    reason = rule["then"]["reason"]
    if reason not in {
        "ACCOUNT_TAKEOVER",
        "MULE_ACTIVITY",
        "SOCIAL_ENGINEERING_SCAM",
        "CARD_TESTING",
        "DORMANT_REACTIVATION",
        "NONE",
    }:
        raise CompilationError(
            f"{reason} is not a reason code",
            rule_id=rule.get("id"),
        )

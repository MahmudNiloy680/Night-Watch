"""The HTTP layer of Night Watch.

The API maps the Problem Statement's error table to HTTP responses and hands
every valid event to the sequence coordinator. It keeps HTTP concerns out of
the rule engine and the bank mechanics.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from night_watch.domain.bank import MONEY_IN_TYPES, MONEY_OUT_TYPES, apply_event
from night_watch.domain.events import validate_event
from night_watch.domain.validation import RequestValidationError, validate_request
from night_watch.engine.compiler import CompilationError, compile_ruleset
from night_watch.state.coordinator import SequenceCoordinator, SequenceError
from night_watch.state.session import SessionState

router = APIRouter()

#: The HTTP status of each error of the Problem Statement's error table.
ERROR_STATUS: dict[str, int] = {
    "MALFORMED_JSON": 400,
    "MISSING_FIELD": 400,
    "INVALID_FIELD": 400,
    "UNKNOWN_TYPE": 400,
    "UNKNOWN_SESSION": 400,
    "UNKNOWN_ACCOUNT": 400,
    "PAYLOAD_MISMATCH": 409,
    "STALE_SEQ": 409,
    "COMPILATION_FAILED": 422,
}

#: The coordinator holds the state of every session.
coordinator = SequenceCoordinator()

#: The gap timeout of a session that has not started yet.
DEFAULT_GAP_TIMEOUT_MS = 1500


def _error(code: str) -> JSONResponse:
    """The error response of the Problem Statement's error table."""
    return JSONResponse(status_code=ERROR_STATUS[code], content={"error": code})


def _ack() -> dict[str, Any]:
    """The response of an event that carries no decision."""
    return {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }


@router.get("/health")
def health() -> dict[str, str]:
    """The health of the service."""
    return {"status": "ok"}


@router.post("/decide")
async def decide(request: Request) -> Any:
    """Decide one event.

    The handler reads the body asynchronously, then hands the event to the
    sequence coordinator in a threadpool: the coordinator blocks while it
    waits for a missing sequence number, and that wait must not stall the
    event loop.
    """
    try:
        raw = await request.body()
    except (ClientDisconnect, HTTPException):
        # The client went away before the body arrived: there is nothing to
        # decide, and nothing to answer.
        return _error("MALFORMED_JSON")

    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return _error("MALFORMED_JSON")

    try:
        validate_request(data)
    except RequestValidationError as exc:
        return _error(exc.code)

    event = _as_event(data)

    return await run_in_threadpool(_handle, event)


def _handle(event: dict[str, Any]) -> Any:
    """Run one event through the coordinator."""
    try:
        return coordinator.handle(
            event,
            _process,
            gap_timeout_ms=_gap_timeout(event),
        )
    except SequenceError as exc:
        return _error(exc.code)


def _as_event(data: dict[str, Any]) -> dict[str, Any]:
    """The event as the coordinator sees it.

    The event keeps the timestamps it arrived with, so that a duplicate is
    recognised by the payload it was delivered with. The history and the
    ledger read the timestamp string.
    """
    envelope, _ = validate_event(data)

    event = dict(data)
    event["type"] = str(envelope.type)

    return event


def _gap_timeout(event: dict[str, Any]) -> int:
    """The gap timeout of the session the event belongs to.

    A SESSION_START carries its own timeout. Every later event uses the one
    the session was started with.
    """
    session_id = event.get("session_id")
    record = coordinator.get_session(session_id) if session_id else None

    if record is None:
        return DEFAULT_GAP_TIMEOUT_MS

    config = record.data.get("config")

    if config is None:
        return DEFAULT_GAP_TIMEOUT_MS

    return config.gap_timeout_ms


def _process(event: dict[str, Any], record) -> dict[str, Any]:
    """Run one event through the pipeline, inside its session."""
    event_type = event["type"]

    if event_type == "SESSION_START":
        return _session_start(event, record)

    state: SessionState = record.data["state"]

    _check_time_order(event, state)

    if event_type == "RULES_UPDATE":
        _record_time(event, state)
        return _rules_update(event, state)

    if event_type == "SESSION_END":
        _record_time(event, state)
        return _ack()

    if event_type == "ANALYST_VERDICT":
        _apply_verdict(event, state)
        _record_time(event, state)
        return _ack()

    _check_accounts(event, state)

    _record_time(event, state)

    response = apply_event(
        event,
        ledger=state.ledger,
        history=state.history,
        ruleset=state.active_ruleset,
        payees=state.payees,
    )

    # Only the events that reached the rule engine enter the history
    # (Rule Language Section 1.6, step 6).
    state.history.record(event)

    state.decisions[event["seq"]] = response

    return response


def _check_time_order(event: dict[str, Any], state: SessionState) -> None:
    """Check that the event happened after the one before it.

    Problem Statement Section 7.2: ``ts`` is strictly increasing with seq,
    so a higher seq always happened later. An event that breaks the order
    is a malformed event, and it changes nothing.

    The comparison is made against the last event the night processed, not
    against the event with the seq just below this one. A sequence number
    may be missing for good: when the gap timeout gives a gap up, the night
    moves past the missing seq, and the event that follows it is still later
    than the one before the gap.
    """
    last = state.last_event

    if last is None:
        return

    if _timestamp(event) <= last[1]:
        raise SequenceError("INVALID_FIELD", consumes_turn=False)


def _record_time(event: dict[str, Any], state: SessionState) -> None:
    """Remember the event time of an event the night accepted.

    The event time is recorded only once the event has passed every check,
    because an event that is rejected changes no state (Problem Statement
    Section 8.4). The event that comes after it may therefore carry the same
    event time.
    """
    state.last_event = (event["seq"], _timestamp(event))


def _timestamp(event: dict[str, Any]) -> datetime:
    """The event time of an event."""
    value = event["ts"]
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _session_start(event: dict[str, Any], record) -> dict[str, Any]:
    """Open a night and compile its first ruleset.

    A ruleset that cannot be compiled leaves the night with its config and
    accounts but without active rules (Problem Statement Section 8.4). The
    event still takes its seq's turn, so the failure is raised as a sequence
    error and answered with a 422.
    """
    _, payload = validate_event(event)

    config = payload.config

    state = SessionState(session_id=event["session_id"], config=config)
    record.data["state"] = state
    record.data["config"] = config

    state.last_event = (event["seq"], _timestamp(event))

    try:
        state.active_ruleset = compile_ruleset(config.rules)
    except CompilationError as exc:
        state.active_ruleset = None
        raise SequenceError("COMPILATION_FAILED") from exc

    return _ack()


def _rules_update(event: dict[str, Any], state: SessionState) -> dict[str, Any]:
    """Replace the live ruleset.

    A ruleset that cannot be compiled leaves the previous ruleset in force
    (Problem Statement Section 8.4).
    """
    _, payload = validate_event(event)

    try:
        compiled = compile_ruleset(payload.rules)
    except CompilationError as exc:
        raise SequenceError("COMPILATION_FAILED") from exc

    state.active_ruleset = compiled

    return _ack()


def _check_accounts(event: dict[str, Any], state: SessionState) -> None:
    """Reject an event that names an account the night does not have.

    Problem Statement Section 8.4: UNKNOWN_ACCOUNT is a money event's
    ``account_id``, or the ``counterparty.account_id`` of an INTERNAL
    transfer, that is not in ``config.accounts``.
    """
    event_type = event["type"]

    if event_type not in MONEY_OUT_TYPES and event_type not in MONEY_IN_TYPES:
        return

    account_id = event.get("account_id")

    if account_id is not None and not state.is_known_account(account_id):
        raise SequenceError("UNKNOWN_ACCOUNT", consumes_turn=False)

    if event_type == "TRANSFER" and event.get("rail") == "INTERNAL":
        counterparty = event.get("counterparty")

        if isinstance(counterparty, dict):
            payee = counterparty.get("account_id")

            if payee is not None and not state.is_known_account(payee):
                raise SequenceError("UNKNOWN_ACCOUNT", consumes_turn=False)


def _apply_verdict(event: dict[str, Any], state: SessionState) -> None:
    """Apply an analyst verdict to the event it names.

    Problem Statement Section 10.4: a FRAUD verdict on a TRANSFER also
    tells the bank that the payee is a fraudster, whatever was decided about
    that transfer.
    """
    _, payload = validate_event(event)

    ref_seq = payload.ref_seq
    verdict = payload.verdict

    payee_account_id = state.payees.get(ref_seq)

    state.ledger.resolve_hold(ref_seq, verdict, payee_account_id=payee_account_id)

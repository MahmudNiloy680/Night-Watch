from __future__ import annotations

import copy
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class SequenceError(Exception):
    """A rejection of one event.

    Problem Statement Section 8.4 draws two kinds of rejection apart:

    * a 422 (``COMPILATION_FAILED``) *does* take its seq's turn, and an exact
      duplicate replays the same 422 (Rule Language Section 1.8);
    * a 400 changes no state, is not stored, and does not take its seq's
      turn.

    ``consumes_turn`` says which kind of rejection this is. It defaults to
    True, because the terminal rejections are the common case.
    """

    def __init__(self, code: str, *, consumes_turn: bool = True):
        self.code = code
        self.consumes_turn = consumes_turn
        super().__init__(code)


@dataclass
class PendingEvent:
    payload_key: str
    event: dict[str, Any]
    completed: threading.Event = field(default_factory=threading.Event)
    response: dict[str, Any] | None = None
    error: Exception | None = None
    error_code: str | None = None


@dataclass
class SessionRecord:
    session_id: str
    next_seq: int = 1
    data: dict[str, Any] = field(default_factory=dict)
    responses: dict[int, dict[str, Any]] = field(default_factory=dict)
    payload_keys: dict[int, str] = field(default_factory=dict)
    rejections: dict[int, str] = field(default_factory=dict)
    pending: dict[int, PendingEvent] = field(default_factory=dict)
    gap_started_at: float | None = None
    condition: threading.Condition = field(
        default_factory=threading.Condition
    )


Processor = Callable[
    [dict[str, Any], SessionRecord],
    dict[str, Any],
]


def payload_key(event: dict[str, Any]) -> str:
    return json.dumps(
        event,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


class SequenceCoordinator:
    """Orders events independently for every session."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}
        self._sessions_lock = threading.Lock()

    def handle(
        self,
        event: dict[str, Any],
        processor: Processor,
        gap_timeout_ms: int = 1500,
    ) -> dict[str, Any]:
        session_id = event["session_id"]
        key = payload_key(event)

        if event["type"] == "SESSION_START":
            return self._start(event, key, processor)

        with self._sessions_lock:
            record = self._sessions.get(session_id)

        if record is None:
            raise SequenceError("UNKNOWN_SESSION")

        return self._submit(
            record,
            event,
            key,
            processor,
            gap_timeout_ms,
        )

    def _start(
        self,
        event: dict[str, Any],
        key: str,
        processor: Processor,
    ) -> dict[str, Any]:
        session_id = event["session_id"]

        with self._sessions_lock:
            existing = self._sessions.get(session_id)

            if existing is not None:
                with existing.condition:
                    return self._replay_or_reject(existing, 1, key)

            if event["seq"] != 1:
                raise SequenceError("STALE_SEQ")

            record = SessionRecord(session_id=session_id)
            self._sessions[session_id] = record

            try:
                response = processor(event, record)
            except SequenceError as exc:
                # The night still exists with its config and accounts, but it
                # has no active rules. The rejection is stored, so an exact
                # duplicate replays the same 422.
                record.rejections[1] = exc.code
                record.payload_keys[1] = key
                record.next_seq = 2
                raise
            except Exception:
                self._sessions.pop(session_id, None)
                raise

            response = copy.deepcopy(response)
            record.responses[1] = response
            record.payload_keys[1] = key
            record.next_seq = 2
            return copy.deepcopy(response)

    def _replay_or_reject(
        self,
        record: SessionRecord,
        seq: int,
        key: str,
    ) -> dict[str, Any]:
        previous_key = record.payload_keys.get(seq)

        if previous_key != key:
            raise SequenceError("PAYLOAD_MISMATCH")

        rejection = record.rejections.get(seq)

        if rejection is not None:
            raise SequenceError(rejection)

        return copy.deepcopy(record.responses[seq])

    def _submit(
        self,
        record: SessionRecord,
        event: dict[str, Any],
        key: str,
        processor: Processor,
        gap_timeout_ms: int,
    ) -> dict[str, Any]:
        seq = event["seq"]
        timeout = gap_timeout_ms / 1000

        with record.condition:
            if seq in record.responses or seq in record.rejections:
                return self._replay_or_reject(record, seq, key)

            if seq < record.next_seq:
                raise SequenceError("STALE_SEQ")

            existing = record.pending.get(seq)

            if existing is not None:
                if existing.payload_key != key:
                    raise SequenceError("PAYLOAD_MISMATCH")
                pending = existing
            else:
                pending = PendingEvent(key, copy.deepcopy(event))
                record.pending[seq] = pending

            if seq == record.next_seq:
                self._drain(record, processor)

            while not pending.completed.is_set():
                if record.gap_started_at is None:
                    record.gap_started_at = time.monotonic()

                elapsed = time.monotonic() - record.gap_started_at
                remaining = timeout - elapsed

                if remaining <= 0:
                    self._give_up_gap_and_drain(record, processor)
                    continue

                record.condition.wait(timeout=remaining)

            if pending.error is not None:
                raise pending.error

            return copy.deepcopy(pending.response)

    def _give_up_gap_and_drain(
        self,
        record: SessionRecord,
        processor: Processor,
    ) -> None:
        if not record.pending:
            record.gap_started_at = None
            return

        next_available = min(record.pending)

        # Missing sequence numbers are now permanently given up.
        record.next_seq = max(record.next_seq, next_available)

        self._drain(record, processor)

    def _drain(
        self,
        record: SessionRecord,
        processor: Processor,
    ) -> None:
        while record.next_seq in record.pending:
            seq = record.next_seq
            pending = record.pending.pop(seq)

            try:
                response = processor(pending.event, record)
                response = copy.deepcopy(response)

                record.responses[seq] = response
                record.payload_keys[seq] = pending.payload_key
                pending.response = response
                record.next_seq += 1
            except SequenceError as exc:
                # A terminal rejection still takes the sequence turn, and an
                # exact duplicate replays the same rejection. A 400 changes
                # no state and takes no turn, so nothing is stored and a
                # later event at the same seq is accepted afresh.
                if exc.consumes_turn:
                    record.rejections[seq] = exc.code
                    record.payload_keys[seq] = pending.payload_key
                    record.next_seq += 1

                pending.error = exc
                pending.error_code = exc.code
                pending.completed.set()
                record.condition.notify_all()
                raise
            except Exception as exc:
                pending.error = exc
                # Do not silently consume an event if processing failed.
                record.pending[seq] = pending
                pending.completed.set()
                record.condition.notify_all()
                raise
            else:
                pending.completed.set()

        if record.pending:
            record.gap_started_at = time.monotonic()
        else:
            record.gap_started_at = None

        record.condition.notify_all()

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._sessions_lock:
            return self._sessions.get(session_id)

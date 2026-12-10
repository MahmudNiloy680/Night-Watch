import threading
import time

import pytest

from night_watch.state.coordinator import (
    SequenceCoordinator,
    SequenceError,
)


def event(session, seq, event_type="LOGIN", marker=None):
    return {
        "session_id": session,
        "seq": seq,
        "type": event_type,
        "ts": f"2026-12-10T22:30:{seq:02d}+06:00",
        "received_at": f"2026-12-10T22:30:{seq:02d}+06:00",
        "marker": marker,
    }


def processor(data, record):
    record.data.setdefault("processed", []).append(data["seq"])
    return {"decision": "ACK", "seq": data["seq"]}


def start(coordinator, session="S-1"):
    return coordinator.handle(
        event(session, 1, "SESSION_START"),
        processor,
    )


def test_start_and_sequential_events():
    coordinator = SequenceCoordinator()

    assert start(coordinator) == {"decision": "ACK", "seq": 1}
    assert coordinator.handle(event("S-1", 2), processor) == {
        "decision": "ACK",
        "seq": 2,
    }

    record = coordinator.get_session("S-1")
    assert record.data["processed"] == [1, 2]
    assert record.next_seq == 3


def test_duplicate_replays_original_response():
    coordinator = SequenceCoordinator()
    start(coordinator)

    first = coordinator.handle(event("S-1", 2), processor)
    duplicate = coordinator.handle(event("S-1", 2), processor)

    assert duplicate == first
    assert coordinator.get_session("S-1").data["processed"] == [1, 2]


def test_changed_duplicate_returns_payload_mismatch():
    coordinator = SequenceCoordinator()
    start(coordinator)
    coordinator.handle(event("S-1", 2, marker="first"), processor)

    with pytest.raises(SequenceError, match="PAYLOAD_MISMATCH"):
        coordinator.handle(event("S-1", 2, marker="changed"), processor)


def test_unknown_session():
    coordinator = SequenceCoordinator()

    with pytest.raises(SequenceError, match="UNKNOWN_SESSION"):
        coordinator.handle(event("missing", 2), processor)


def test_out_of_order_event_waits_then_processes_in_order():
    coordinator = SequenceCoordinator()
    start(coordinator)

    result = {}

    def send_seq_3():
        result["seq3"] = coordinator.handle(
            event("S-1", 3),
            processor,
            gap_timeout_ms=500,
        )

    worker = threading.Thread(target=send_seq_3)
    worker.start()
    time.sleep(0.03)

    result["seq2"] = coordinator.handle(event("S-1", 2), processor)

    worker.join(timeout=1)

    assert not worker.is_alive()
    assert result["seq2"]["seq"] == 2
    assert result["seq3"]["seq"] == 3
    assert coordinator.get_session("S-1").data["processed"] == [1, 2, 3]


def test_missing_sequence_is_given_up_after_timeout():
    coordinator = SequenceCoordinator()
    start(coordinator)

    response = coordinator.handle(
        event("S-1", 3),
        processor,
        gap_timeout_ms=20,
    )

    assert response["seq"] == 3
    assert coordinator.get_session("S-1").next_seq == 4

    with pytest.raises(SequenceError, match="STALE_SEQ"):
        coordinator.handle(event("S-1", 2), processor)


def test_sessions_are_isolated():
    coordinator = SequenceCoordinator()
    start(coordinator, "S-1")
    start(coordinator, "S-2")

    coordinator.handle(event("S-1", 2), processor)
    coordinator.handle(event("S-2", 2), processor)

    assert coordinator.get_session("S-1").data["processed"] == [1, 2]
    assert coordinator.get_session("S-2").data["processed"] == [1, 2]


def rejecting_processor(data, record):
    """A processor that rejects seq 2 the way a failed compilation does."""
    if data["seq"] == 2:
        raise SequenceError("COMPILATION_FAILED")

    record.data.setdefault("processed", []).append(data["seq"])
    return {"decision": "ACK", "seq": data["seq"]}


def test_rejected_event_consumes_its_sequence_turn():
    coordinator = SequenceCoordinator()
    start(coordinator)

    with pytest.raises(SequenceError) as exc:
        coordinator.handle(event("S-1", 2), rejecting_processor)

    assert exc.value.code == "COMPILATION_FAILED"

    record = coordinator.get_session("S-1")

    assert record.next_seq == 3
    assert record.rejections[2] == "COMPILATION_FAILED"
    assert 2 not in record.pending


def test_duplicate_of_rejected_event_replays_the_same_rejection():
    coordinator = SequenceCoordinator()
    start(coordinator)

    with pytest.raises(SequenceError):
        coordinator.handle(event("S-1", 2), rejecting_processor)

    with pytest.raises(SequenceError) as exc:
        coordinator.handle(event("S-1", 2), rejecting_processor)

    assert exc.value.code == "COMPILATION_FAILED"
    # The rejected event must not be processed a second time.
    assert coordinator.get_session("S-1").data["processed"] == [1]
    # The rejection is stored, not left waiting.
    assert 2 not in coordinator.get_session("S-1").pending


def test_duplicate_of_rejected_event_with_changed_payload_is_a_mismatch():
    coordinator = SequenceCoordinator()
    start(coordinator)

    with pytest.raises(SequenceError):
        coordinator.handle(event("S-1", 2), rejecting_processor)

    with pytest.raises(SequenceError) as exc:
        coordinator.handle(
            event("S-1", 2, marker="changed"),
            rejecting_processor,
        )

    assert exc.value.code == "PAYLOAD_MISMATCH"


def test_rejected_event_does_not_block_later_sequences():
    coordinator = SequenceCoordinator()
    start(coordinator)

    with pytest.raises(SequenceError):
        coordinator.handle(event("S-1", 2), rejecting_processor)

    assert coordinator.handle(event("S-1", 3), rejecting_processor) == {
        "decision": "ACK",
        "seq": 3,
    }
    assert coordinator.get_session("S-1").next_seq == 4


def test_unexpected_error_does_not_consume_the_sequence_turn():
    coordinator = SequenceCoordinator()
    start(coordinator)

    def failing_processor(data, record):
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        coordinator.handle(event("S-1", 2), failing_processor)

    record = coordinator.get_session("S-1")

    assert record.next_seq == 2
    assert record.rejections == {}
    assert 2 in record.pending


def test_failed_session_start_keeps_the_night_initialized():
    coordinator = SequenceCoordinator()

    def failing_start(data, record):
        record.data["config"] = {"accounts": ["A-1"]}
        record.data["active_ruleset"] = None
        raise SequenceError("COMPILATION_FAILED")

    with pytest.raises(SequenceError) as exc:
        coordinator.handle(
            event("S-1", 1, "SESSION_START"),
            failing_start,
        )

    assert exc.value.code == "COMPILATION_FAILED"

    record = coordinator.get_session("S-1")

    assert record is not None
    assert record.data["config"] == {"accounts": ["A-1"]}
    assert record.data["active_ruleset"] is None
    assert record.next_seq == 2
    assert record.rejections[1] == "COMPILATION_FAILED"


def test_duplicate_of_failed_session_start_replays_the_same_rejection():
    coordinator = SequenceCoordinator()

    def failing_start(data, record):
        raise SequenceError("COMPILATION_FAILED")

    with pytest.raises(SequenceError):
        coordinator.handle(event("S-1", 1, "SESSION_START"), failing_start)

    with pytest.raises(SequenceError) as exc:
        coordinator.handle(event("S-1", 1, "SESSION_START"), failing_start)

    assert exc.value.code == "COMPILATION_FAILED"
    # The night survives the failed start; it is not torn down.
    assert coordinator.get_session("S-1") is not None


def test_night_continues_after_a_failed_session_start():
    coordinator = SequenceCoordinator()

    def failing_start(data, record):
        record.data["config"] = {"accounts": ["A-1"]}
        raise SequenceError("COMPILATION_FAILED")

    with pytest.raises(SequenceError):
        coordinator.handle(event("S-1", 1, "SESSION_START"), failing_start)

    assert coordinator.handle(event("S-1", 2), processor) == {
        "decision": "ACK",
        "seq": 2,
    }
    assert coordinator.get_session("S-1").data["processed"] == [2]


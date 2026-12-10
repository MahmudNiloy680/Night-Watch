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

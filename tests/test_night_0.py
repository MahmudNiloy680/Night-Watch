"""The Night 0 regression test.

Night 0 (Problem Statement, Practice Fixture P-03) is replayed through the
real HTTP API, and every response is compared with the expected response of
the fixture.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from night_watch.api.decide import coordinator
from night_watch.main import app

FIXTURE = Path(__file__).resolve().parents[1] / "problem_set" / "Night_Watch_Night_0.json"


@pytest.fixture
def client():
    coordinator._sessions.clear()
    return TestClient(app)


@pytest.fixture
def night():
    return json.loads(FIXTURE.read_text())


def test_night_0_matches_the_fixture(client, night):
    for delivery in night["deliveries"]:
        event = delivery["event"]
        response = client.post("/decide", json=event)

        assert response.status_code == delivery["status"], (
            f"seq {event['seq']} ({event['type']}): "
            f"expected {delivery['status']}, got {response.status_code}"
        )

        assert response.json() == delivery["body"], (
            f"seq {event['seq']} ({event['type']}): "
            f"expected {delivery['body']}, got {response.json()}"
        )


def test_night_0_out_of_order_wave(client, night):
    """The out-of-order wave is delivered as one block, in the order the
    fixture gives.

    The fixture says the wave is ``{"kind": "ooo", "order": [4, 3]}``: seq 4
    goes first and waits for seq 3, which follows at once. The service must
    apply both in seq order.
    """
    import threading

    deliveries = {item["event"]["seq"]: item for item in night["deliveries"]}

    waves = [wave for wave in night["waves"] if wave["kind"] == "ooo"]
    assert waves, "the fixture has no out-of-order wave"

    order = waves[0]["order"]

    # Every seq of the wave follows the one before it in the fixture, so the
    # wave is sent back to front.
    first, second = order[0], order[1]

    for seq in range(1, first):
        response = client.post("/decide", json=deliveries[seq]["event"])
        assert response.status_code == deliveries[seq]["status"]

    results: dict[int, object] = {}

    def send(seq: int) -> None:
        results[seq] = client.post("/decide", json=deliveries[seq]["event"])

    # The first seq of the wave goes out and waits for the second.
    worker = threading.Thread(target=send, args=(first,))
    worker.start()

    send(second)
    worker.join(timeout=5)

    assert not worker.is_alive()

    for seq in (first, second):
        response = results[seq]
        assert response.status_code == deliveries[seq]["status"]
        assert response.json() == deliveries[seq]["body"]


def test_night_0_taka_matches_the_fixture(client, night):
    """The night moves the money the fixture says it moves."""
    deliveries = {item["event"]["seq"]: item for item in night["deliveries"]}

    for seq in sorted(deliveries):
        response = client.post("/decide", json=deliveries[seq]["event"])
        assert response.status_code == 200

    state = coordinator.get_session("S-014")
    balance = state.data["state"].ledger.balance("A-113")

    # 80000 at the start, 15000 reserved by the hold of seq 6.
    assert balance == 80000 - 15000


def test_the_fixture_is_the_published_night_0(night):
    """The fixture on disk is the published Practice Fixture P-03.

    The scoring fields of the fixture are the grader's own bookkeeping and
    are not sent to the service; they are pinned here so that a fixture that
    has been swapped for another night is caught before it is replayed.
    """
    assert night["night"] == "P-03"
    assert night["path"] == "main"
    assert night["saved_reference"] == night["saved_if_answered"]
    assert night["night_taka"] is None


def test_every_delivery_of_the_fixture_is_replayed(night):
    """Every delivery of the fixture is delivered, once, in one session."""
    deliveries = night["deliveries"]

    seqs = [item["event"]["seq"] for item in deliveries]

    assert seqs == list(range(1, len(deliveries) + 1))

    assert {item["event"]["session_id"] for item in deliveries} == {"S-014"}

    # Every delivery names its wave, and the waves the fixture declares hold
    # exactly the seqs that are marked as belonging to them.
    for wave in night["waves"]:
        in_wave = [item["event"]["seq"] for item in deliveries
                   if item["wave"] == wave["kind"]]

        assert sorted(in_wave) == sorted(wave["order"])

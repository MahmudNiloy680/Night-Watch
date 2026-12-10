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
    """The out-of-order wave is delivered as one block, in the order [4, 3].

    The service must wait for seq 3, then apply both in seq order.
    """
    import threading

    deliveries = {item["event"]["seq"]: item for item in night["deliveries"]}

    for seq in (1, 2):
        response = client.post("/decide", json=deliveries[seq]["event"])
        assert response.status_code == deliveries[seq]["status"]

    results: dict[int, object] = {}

    def send(seq: int) -> None:
        results[seq] = client.post("/decide", json=deliveries[seq]["event"])

    # Seq 4 goes first and waits for seq 3, which follows at once.
    worker = threading.Thread(target=send, args=(4,))
    worker.start()

    send(3)
    worker.join(timeout=5)

    assert not worker.is_alive()

    for seq in (3, 4):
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

from fastapi.testclient import TestClient

from night_watch.main import app


def test_decide_is_explicitly_unimplemented_during_bootstrap() -> None:
    client = TestClient(app)
    response = client.post("/decide", json={})

    assert response.status_code == 200
    assert response.json() == {"error": "NOT_IMPLEMENTED"}

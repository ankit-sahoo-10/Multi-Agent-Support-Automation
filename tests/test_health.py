from fastapi.testclient import TestClient

from app.main import app


def test_health():
    assert TestClient(app).get("/healthz").json() == {"status": "ok"}


def test_tickets_without_key_returns_503():
    with TestClient(app) as client:
        app.state.orchestrator = None
        assert client.post("/tickets", json={"message": "hi"}).status_code == 503

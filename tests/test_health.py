from fastapi.testclient import TestClient

from app.main import app


def test_health():
    assert TestClient(app).get("/healthz").json() == {"status": "ok"}


def test_tickets_without_key_returns_503():
    with TestClient(app) as client:
        app.state.orchestrator = None
        assert client.post("/tickets", json={"message": "hi"}).status_code == 503


def test_session_history_is_passed_to_orchestrator():
    from app.orchestrator import TicketResult

    seen = []

    class StubOrchestrator:
        async def handle(self, message, history=""):
            seen.append(history)
            return TicketResult(ticket_id="t", status="resolved", intent="other", agent="action", reply=f"re: {message}")

    with TestClient(app) as client:
        app.state.orchestrator = StubOrchestrator()
        first = client.post("/tickets", json={"message": "where is ORD-1001?"}).json()
        client.post("/tickets", json={"message": "and when will it arrive?", "session_id": first["session_id"]})
    assert seen[0] == ""
    assert seen[1] == "customer: where is ORD-1001?\nagent: re: where is ORD-1001?"

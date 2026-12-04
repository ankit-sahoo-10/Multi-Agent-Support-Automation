import pytest

from app.agents.router import find_order_id, route
from tests.fakes import FakeLLM, as_json, text


@pytest.mark.anyio
async def test_route_refund():
    llm = FakeLLM(as_json({"intent": "refund", "order_id": "ORD-1042", "summary": "Wants a refund"}))
    r, _, _ = await route(llm, "My order ORD-1042 arrived broken, refund please")
    assert (r.intent, r.order_id, r.agent) == ("refund", "ORD-1042", "action")
    assert llm.calls[0]["json_schema"]["properties"]["intent"]["enum"]


@pytest.mark.anyio
async def test_route_policy_and_other():
    r, _, _ = await route(FakeLLM(as_json({"intent": "policy_question", "order_id": None, "summary": "x"})), "return policy?")
    assert r.agent == "retrieval"
    r, _, _ = await route(FakeLLM(as_json({"intent": "other", "order_id": None, "summary": "x"})), "I want to talk to a manager")
    assert r.agent == "human"


@pytest.mark.anyio
async def test_route_falls_back_on_bad_json_and_finds_order_in_text():
    r, _, _ = await route(FakeLLM(text("not json")), "where is ord 1007?")
    assert r.intent == "other" and r.order_id == "ORD-1007"


def test_find_order_id():
    assert find_order_id("order ord-1234 please") == "ORD-1234"
    assert find_order_id("no id here") is None


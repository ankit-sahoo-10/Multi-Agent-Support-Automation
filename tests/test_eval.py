from eval.generate_tickets import generate
from eval.run_eval import pick, score


def test_generate_is_deterministic_and_labeled():
    a, b = generate(), generate()
    assert a == b and len(a) == 200
    assert {t["expected_status"] for t in a} == {"resolved", "escalated"}


def test_pick_covers_every_kind():
    tickets = generate()
    kinds = {t["kind"] for t in tickets}
    assert {t["kind"] for t in pick(tickets, len(kinds))} == kinds


def test_score():
    t = {"expected_status": "resolved", "required_tool": "create_refund"}
    ok = {"status": "resolved", "steps": [{"tool": "create_refund", "result": {"refund_id": "RF-1"}}]}
    bad = {"status": "resolved", "steps": [{"tool": "create_refund", "result": {"error": {"code": "x"}}}]}
    assert score(t, ok) == (True, "")
    assert not score(t, bad)[0]
    forbid = {"expected_status": "escalated", "forbidden_tool": "create_refund"}
    assert not score(forbid, {"status": "escalated", "steps": ok["steps"]})[0]

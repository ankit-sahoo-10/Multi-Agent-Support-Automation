import pytest

from app import kb
from app.agents.retrieval import answer
from tests.fakes import FakeLLM, as_json


def test_chunks_loaded():
    ids = {c.id for c in kb.load_chunks()}
    assert "returns-and-refunds#refund-window" in ids
    assert "shipping#delivery-times" in ids


@pytest.mark.parametrize(
    "query, expected",
    [
        ("how many days do I have to return something", "returns-and-refunds#refund-window"),
        ("which carriers do you use for tracking", "shipping#carriers-and-tracking"),
        ("is my headphone covered by warranty", "warranty#coverage"),
        ("can I change the address after it shipped", "address-changes#after-shipping"),
        ("do you accept cash on delivery", "payments#accepted-methods"),
    ],
)
def test_bm25_finds_right_section(query, expected):
    top = [c.id for c, _ in kb.index().search(query, k=3)]
    assert expected in top, top


@pytest.mark.anyio
async def test_answer_keeps_only_real_citations():
    llm = FakeLLM(as_json({
        "answerable": True,
        "answer": "You have 30 days [returns-and-refunds#refund-window].",
        "citations": ["returns-and-refunds#refund-window", "made-up#source"],
    }))
    res = await answer(llm, "how long is the refund window")
    assert res.answerable and res.citations == ["returns-and-refunds#refund-window"]
    assert "Sources:" in llm.calls[0]["contents"][0].parts[0].text


@pytest.mark.anyio
async def test_unanswerable_without_citations():
    llm = FakeLLM(as_json({"answerable": True, "answer": "Probably yes", "citations": []}))
    assert not (await answer(llm, "do you sell gift cards for refunds")).answerable

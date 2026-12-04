"""Retrieval agent: answers policy questions from the knowledge base with citations."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from app import kb
from app.llm import LLM, user

SYSTEM = """You are the policy agent of an e-commerce support team.
Answer the customer's question using ONLY the numbered sources provided.
- Cite every source you use by its id in square brackets, e.g. [shipping#delivery-times].
- Keep the answer short, friendly and specific.
- If the sources do not answer the question, set answerable to false and do not guess."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean"},
        "answer": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answerable", "answer", "citations"],
}


@dataclass
class PolicyAnswer:
    answerable: bool
    answer: str
    citations: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


async def answer(llm: LLM, question: str, k: int = 3) -> PolicyAnswer:
    results = kb.index().search(question, k=k)
    if not results:
        return PolicyAnswer(False, "")
    prompt = f"Sources:\n\n{kb.format_sources(results)}\n\nCustomer question: {question}"
    res = await llm.generate([user(prompt)], system=SYSTEM, json_schema=SCHEMA)
    try:
        data = json.loads(res.text)
    except json.JSONDecodeError:
        return PolicyAnswer(False, "", input_tokens=res.input_tokens, output_tokens=res.output_tokens)

    # Keep only citations that point at sources we actually gave the model.
    valid = {c.id for c, _ in results}
    citations = [c for c in data.get("citations", []) if c in valid]
    ok = bool(data.get("answerable")) and bool(citations)
    return PolicyAnswer(ok, data.get("answer", ""), citations, res.input_tokens, res.output_tokens)

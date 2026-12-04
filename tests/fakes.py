"""Scripted stand-in for GeminiLLM."""

import json

from google.genai import types

from app.llm import FunctionCall, LLMResult


class FakeLLM:
    """Returns queued results in order and records every call."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    async def generate(self, contents, *, system, tools=None, json_schema=None):
        self.calls.append({"contents": list(contents), "system": system, "tools": tools, "json_schema": json_schema})
        if not self.results:
            raise AssertionError("FakeLLM ran out of scripted results")
        return self.results.pop(0)


def text(t: str) -> LLMResult:
    return LLMResult(text=t, content=types.Content(role="model", parts=[types.Part.from_text(text=t)]),
                     input_tokens=10, output_tokens=5)


def as_json(obj) -> LLMResult:
    return text(json.dumps(obj))


def call(name: str, **args) -> LLMResult:
    fc = FunctionCall(id=f"call-{name}", name=name, args=args)
    content = types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(id=fc.id, name=name, args=args))])
    return LLMResult(text="", function_calls=[fc], content=content, input_tokens=10, output_tokens=5)

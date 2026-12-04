"""Thin async wrapper around the Gemini API.

Agents depend on the small LLM protocol below, so tests can swap in a
scripted fake instead of calling Gemini.
"""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import errors, types

log = logging.getLogger(__name__)


@dataclass
class FunctionCall:
    id: str | None
    name: str
    args: dict[str, Any]


@dataclass
class LLMResult:
    text: str
    function_calls: list[FunctionCall] = field(default_factory=list)
    content: types.Content | None = None  # model turn, to append to the history
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(Protocol):
    async def generate(
        self,
        contents: list[types.Content],
        *,
        system: str,
        tools: list[types.FunctionDeclaration] | None = None,
        json_schema: dict | None = None,
    ) -> LLMResult: ...


class QuotaExceeded(RuntimeError):
    """The provider asked us to wait longer than is useful (e.g. a daily quota)."""


def _retry_delay(exc: errors.APIError) -> float | None:
    """Seconds the API asked us to wait (google.rpc.RetryInfo), if any."""
    details = (exc.details or {}).get("error", {}).get("details", []) if isinstance(exc.details, dict) else []
    for d in details:
        if d.get("@type", "").endswith("RetryInfo") and str(d.get("retryDelay", "")).endswith("s"):
            try:
                return float(d["retryDelay"][:-1])
            except ValueError:
                return None
    return None


def user(text: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part.from_text(text=text)])


class GeminiLLM:
    RETRY_STATUS = {429, 500, 502, 503, 504}

    MAX_WAIT = 60.0  # longer waits mean a daily quota; fail instead of hanging

    def __init__(self, api_key: str, model: str, max_retries: int = 4):
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.max_retries = max_retries

    async def generate(self, contents, *, system, tools=None, json_schema=None) -> LLMResult:
        config = types.GenerateContentConfig(system_instruction=system, temperature=0)
        if tools:
            config.tools = [types.Tool(function_declarations=tools)]
            config.automatic_function_calling = types.AutomaticFunctionCallingConfig(disable=True)
        if json_schema:
            config.response_mime_type = "application/json"
            config.response_json_schema = json_schema

        for attempt in range(self.max_retries + 1):
            try:
                resp = await self.client.aio.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
                break
            except errors.APIError as exc:
                if exc.code not in self.RETRY_STATUS or attempt == self.max_retries:
                    raise
                asked = _retry_delay(exc)
                if asked is not None and asked > self.MAX_WAIT:
                    raise QuotaExceeded(f"{self.model}: quota exhausted, retry in {asked:.0f}s") from exc
                delay = asked if asked is not None else min(30, 2**attempt + random.random())
                log.warning("gemini %s, retrying in %.1fs", exc.code, delay)
                await asyncio.sleep(delay)

        calls = [FunctionCall(id=fc.id, name=fc.name, args=dict(fc.args or {})) for fc in (resp.function_calls or [])]
        usage = resp.usage_metadata
        return LLMResult(
            text="" if calls else (resp.text or ""),
            function_calls=calls,
            content=resp.candidates[0].content if resp.candidates else None,
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=(usage.candidates_token_count or 0) if usage else 0,
        )

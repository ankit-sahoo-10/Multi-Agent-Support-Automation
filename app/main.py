"""Support automation API."""

import uuid
from contextlib import asynccontextmanager

import redis.asyncio as aioredis

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.llm import GeminiLLM, QuotaExceeded
from app.memory import InMemoryMemory, RedisMemory, format_history
from app.orchestrator import Orchestrator


class TicketIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=100)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.orchestrator = None
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True) if settings.redis_url else None
    app.state.memory = RedisMemory(redis_client) if redis_client else InMemoryMemory()
    if settings.gemini_api_key:
        app.state.orchestrator = Orchestrator(
            GeminiLLM(settings.gemini_api_key, settings.gemini_model),
            GeminiLLM(settings.gemini_api_key, settings.gemini_fast_model),
            settings.mcp_url,
            max_steps=settings.max_agent_steps,
        )
    yield
    if redis_client:
        await redis_client.aclose()


app = FastAPI(title="Multi-Agent Support Automation", lifespan=lifespan)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/tickets")
async def create_ticket(ticket: TicketIn):
    orch: Orchestrator | None = app.state.orchestrator
    if orch is None:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    session_id = ticket.session_id or uuid.uuid4().hex
    memory = app.state.memory
    history = format_history(await memory.history(session_id))
    try:
        result = await orch.handle(ticket.message, history=history)
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc)) from exc

    await memory.append(session_id, "customer", ticket.message)
    await memory.append(session_id, "agent", result.reply)
    return {"session_id": session_id, **result.to_dict()}

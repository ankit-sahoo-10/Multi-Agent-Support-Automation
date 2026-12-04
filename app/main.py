"""Support automation API."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.llm import GeminiLLM, QuotaExceeded
from app.orchestrator import Orchestrator


class TicketIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=100)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.orchestrator = None
    if settings.gemini_api_key:
        app.state.orchestrator = Orchestrator(
            GeminiLLM(settings.gemini_api_key, settings.gemini_model),
            GeminiLLM(settings.gemini_api_key, settings.gemini_fast_model),
            settings.mcp_url,
            max_steps=settings.max_agent_steps,
        )
    yield


app = FastAPI(title="Multi-Agent Support Automation", lifespan=lifespan)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/tickets")
async def create_ticket(ticket: TicketIn):
    orch: Orchestrator | None = app.state.orchestrator
    if orch is None:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    try:
        result = await orch.handle(ticket.message)
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    return result.to_dict()

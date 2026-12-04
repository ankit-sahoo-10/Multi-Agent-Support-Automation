"""Settings read from environment variables."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "")
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
    # routing, policy answers and review are simpler jobs for a lighter model
    gemini_fast_model: str = os.environ.get("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite")
    company_api_url: str = os.environ.get("COMPANY_API_URL", "http://localhost:8001")
    mcp_url: str = os.environ.get("MCP_URL", "http://localhost:8002/mcp")
    redis_url: str = os.environ.get("REDIS_URL", "")
    database_url: str = os.environ.get("DATABASE_URL", "")
    max_agent_steps: int = int(os.environ.get("MAX_AGENT_STEPS", "6"))


settings = Settings()

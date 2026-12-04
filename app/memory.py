"""Per-session conversation memory, stored in Redis.

Each session keeps its last MAX_TURNS turns as a Redis list and expires after
TTL of inactivity. Without Redis an in-process store with the same interface
is used (fine for local runs, lost on restart).
"""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from typing import Protocol

MAX_TURNS = 10
TTL_SECONDS = 24 * 3600


class Memory(Protocol):
    async def history(self, session_id: str) -> list[dict]: ...
    async def append(self, session_id: str, role: str, text: str) -> None: ...


def format_history(turns: list[dict]) -> str:
    return "\n".join(f"{t['role']}: {t['text']}" for t in turns)


class RedisMemory:
    def __init__(self, redis, max_turns: int = MAX_TURNS, ttl: int = TTL_SECONDS):
        self.redis = redis  # redis.asyncio.Redis
        self.max_turns = max_turns
        self.ttl = ttl

    @staticmethod
    def _key(session_id: str) -> str:
        return f"session:{session_id}"

    async def history(self, session_id: str) -> list[dict]:
        raw = await self.redis.lrange(self._key(session_id), 0, -1)
        return [json.loads(r) for r in raw]

    async def append(self, session_id: str, role: str, text: str) -> None:
        key = self._key(session_id)
        turn = json.dumps({"role": role, "text": text, "ts": int(time.time())})
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.rpush(key, turn)
            pipe.ltrim(key, -self.max_turns, -1)
            pipe.expire(key, self.ttl)
            await pipe.execute()


class InMemoryMemory:
    def __init__(self, max_turns: int = MAX_TURNS):
        self.sessions: dict[str, deque] = defaultdict(lambda: deque(maxlen=max_turns))

    async def history(self, session_id: str) -> list[dict]:
        return list(self.sessions.get(session_id, []))

    async def append(self, session_id: str, role: str, text: str) -> None:
        self.sessions[session_id].append({"role": role, "text": text, "ts": int(time.time())})

"""PostgreSQL audit log of every ticket and every agent step."""

from __future__ import annotations

import asyncio
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id                TEXT PRIMARY KEY,
    session_id        TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    message           TEXT NOT NULL,
    intent            TEXT NOT NULL,
    agent             TEXT NOT NULL,
    status            TEXT NOT NULL,
    order_id          TEXT,
    reply             TEXT NOT NULL,
    escalation_reason TEXT,
    attempts          INT NOT NULL,
    input_tokens      INT NOT NULL,
    output_tokens     INT NOT NULL,
    latency_ms        INT NOT NULL
);
CREATE INDEX IF NOT EXISTS tickets_status_idx ON tickets (status, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_events (
    id         BIGSERIAL PRIMARY KEY,
    ticket_id  TEXT NOT NULL REFERENCES tickets (id) ON DELETE CASCADE,
    seq        INT NOT NULL,
    type       TEXT NOT NULL,
    payload    JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_events_ticket_idx ON audit_events (ticket_id, seq);
"""


def events_for(result: dict[str, Any]) -> list[tuple[str, dict]]:
    """Flatten a ticket result into ordered audit events."""
    events: list[tuple[str, dict]] = [
        ("route", {"intent": result["intent"], "agent": result["agent"], "order_id": result["order_id"]})
    ]
    reflections = {r["attempt"]: r for r in result["reflections"]}
    attempts = sorted({s["attempt"] for s in result["steps"]} | set(reflections))
    for attempt in attempts:
        for s in result["steps"]:
            if s["attempt"] == attempt:
                events.append(("tool_call", {"attempt": attempt, "tool": s["tool"], "args": s["args"], "result": s["result"]}))
        if attempt in reflections:
            events.append(("reflection", reflections[attempt]))
    if result["citations"]:
        events.append(("retrieval", {"citations": result["citations"]}))
    if result["status"] == "escalated":
        events.append(("escalation", {"reason": result["escalation_reason"]}))
    return events


class AuditLog:
    def __init__(self, conn: psycopg.AsyncConnection):
        self.conn = conn
        self._lock = asyncio.Lock()

    @classmethod
    async def connect(cls, url: str) -> AuditLog:
        conn = await psycopg.AsyncConnection.connect(url, autocommit=True, row_factory=dict_row)
        await conn.execute(SCHEMA)
        return cls(conn)

    async def close(self) -> None:
        await self.conn.close()

    async def record(self, message: str, session_id: str, result: dict[str, Any]) -> None:
        async with self._lock, self.conn.transaction():
            await self.conn.execute(
                """INSERT INTO tickets (id, session_id, message, intent, agent, status, order_id, reply,
                                        escalation_reason, attempts, input_tokens, output_tokens, latency_ms)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (result["ticket_id"], session_id, message, result["intent"], result["agent"], result["status"],
                 result["order_id"], result["reply"], result["escalation_reason"] or None, result["attempts"],
                 result["input_tokens"], result["output_tokens"], result["latency_ms"]),
            )
            async with self.conn.cursor() as cur:
                await cur.executemany(
                    "INSERT INTO audit_events (ticket_id, seq, type, payload) VALUES (%s, %s, %s, %s)",
                    [(result["ticket_id"], i, typ, Jsonb(payload)) for i, (typ, payload) in enumerate(events_for(result))],
                )

    async def ticket(self, ticket_id: str) -> dict | None:
        async with self._lock:
            cur = await self.conn.execute("SELECT * FROM tickets WHERE id = %s", (ticket_id,))
            row = await cur.fetchone()
            if not row:
                return None
            cur = await self.conn.execute(
                "SELECT seq, type, payload, created_at FROM audit_events WHERE ticket_id = %s ORDER BY seq", (ticket_id,))
            row["events"] = await cur.fetchall()
            return row

    async def escalations(self, limit: int = 50) -> list[dict]:
        async with self._lock:
            cur = await self.conn.execute(
                """SELECT id, created_at, message, intent, order_id, escalation_reason
                   FROM tickets WHERE status = 'escalated' ORDER BY created_at DESC LIMIT %s""", (limit,))
            return await cur.fetchall()

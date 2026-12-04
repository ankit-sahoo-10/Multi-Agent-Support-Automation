# Multi-Agent Support Automation

E-commerce support tickets resolved end to end by a small team of Gemini agents. A router
agent classifies each ticket, an action agent works through it with a ReAct loop that
calls internal APIs exposed as MCP tools, a retrieval agent answers policy questions
with citations, and a reviewer checks every reply before it is sent. Anything the agents
cannot handle safely is escalated to a human queue. Conversations are remembered in
Redis and every step is written to a PostgreSQL audit log.

```
                     POST /tickets
                          │
                 ┌────────▼────────┐        Redis: session memory
                 │  Router agent   │        (last 10 turns per session)
                 │ (intent, order) │
                 └──┬─────┬─────┬──┘
        policy      │     │     │   needs a person
   ┌────────────────┘     │     └──────────────────┐
┌──▼───────────────┐ ┌────▼──────────────────┐ ┌───▼────────────┐
│ Retrieval agent  │ │ Action agent (ReAct)  │ │ Human queue    │
│ BM25 over policy │ │ Gemini function calls │ │ GET /escalations│
│ docs + citations │ │   │                   │ └────────────────┘
└──────────────────┘ │   ▼  MCP client       │
                     │ ┌───────────────────┐ │
                     │ │ MCP server        │─┼──► Company API (orders,
                     │ │ 4 typed tools     │ │    shipments, refunds)
                     │ └───────────────────┘ │
                     │ Reviewer: approve or  │
                     │ retry with feedback,  │
                     │ else escalate         │
                     └───────────────────────┘
                                │
                      PostgreSQL audit log (ticket + every step)
```

## What each part does

| Part | Where | Role |
|------|-------|------|
| Router agent | `app/agents/router.py` | Gemini structured output: intent (`order_status`, `shipping`, `refund`, `address_change`, `policy_question`, `other`), order id, summary |
| Action agent | `app/agents/action.py` | ReAct loop: Gemini picks a tool, the result goes back as a function response, repeat (max 6 steps) until it writes the reply or calls `escalate_to_human` |
| Retrieval agent | `app/agents/retrieval.py`, `app/kb.py` | BM25 search over `knowledge/*.md` sections; Gemini answers only from the top sources and cites them; citations not in the sources are dropped |
| Reviewer | `app/agents/critic.py` | Checks the draft reply against the tool results (facts match, no unconfirmed actions, policy respected). Rejected → the action agent retries once with the feedback → still rejected → escalate |
| MCP server | `mcp_server/server.py` | `get_order`, `track_shipment`, `create_refund`, `update_shipping_address`, typed with JSON-schema constraints (e.g. `^ORD-\d{4}$`); business errors come back as `{"error": {"code": ...}}` |
| Company API | `company_api/` | Mock internal REST API with real rules: refunds only for delivered orders within 30 days, once per order, and above $500 only with human approval; addresses change only before shipping |
| Session memory | `app/memory.py` | Redis list per session, last 10 turns, 24 h TTL, so "please refund it" works after "what's the status of ORD-1007?" |
| Audit log | `app/audit.py` | `tickets` row per ticket and ordered `audit_events` (route, each tool call with args and result, each review, escalation) |

Routing, policy answers and reviews use a lighter model (`GEMINI_FAST_MODEL`); the tool-using
action agent uses `GEMINI_MODEL`.

## Run

Needs Docker and a Gemini API key.

```bash
cp .env.example .env        # set GEMINI_API_KEY
docker compose up -d --build
```

```bash
curl -s localhost:8000/tickets -H 'Content-Type: application/json' \
  -d '{"message": "What is the status of my order ORD-1007?"}'

# follow up in the same conversation
curl -s localhost:8000/tickets -H 'Content-Type: application/json' \
  -d '{"message": "I do not need it anymore, please refund it", "session_id": "<session_id from above>"}'

curl -s localhost:8000/escalations          # human queue
curl -s localhost:8000/tickets/<ticket_id>  # full audit trail
```

A response looks like:

```json
{
  "session_id": "8f1c…",
  "ticket_id": "76b45c094710",
  "status": "escalated",
  "intent": "refund",
  "agent": "action",
  "order_id": "ORD-1007",
  "reply": "Thanks for your patience. I've passed your request to a specialist…",
  "escalation_reason": "Refund amount is 769.00, which exceeds the 500 automatic refund limit and requires human approval.",
  "steps": [
    {"attempt": 1, "tool": "get_order", "args": {"order_id": "ORD-1007"}, "result": {"status": "delivered", "total": 769.0, "...": "..."}},
    {"attempt": 1, "tool": "search_policies", "args": {"query": "refund limit"}, "result": {"results": ["..."]}},
    {"attempt": 1, "tool": "create_refund", "args": {"order_id": "ORD-1007", "reason": "..."}, "result": {"error": {"code": "approval_required"}}},
    {"attempt": 1, "tool": "escalate_to_human", "args": {"reason": "..."}, "result": {"status": "escalated"}}
  ],
  "reflections": [],
  "attempts": 1,
  "input_tokens": 5120,
  "output_tokens": 210,
  "latency_ms": 6890
}
```

### Services

| Service | Port | |
|---------|------|-|
| `app` | 8000 | Ticket API (FastAPI) |
| `company-api` | 8001 | Mock internal API, `POST /admin/reset` restores seed data |
| `mcp` | 8002 (internal) | MCP server, streamable HTTP at `/mcp` |
| `redis`, `postgres` | 6379, 5432 | Memory and audit log |

### Configuration

| Variable | Default | |
|----------|---------|-|
| `GEMINI_API_KEY` | – | Required |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Action agent |
| `GEMINI_FAST_MODEL` | `gemini-3.5-flash-lite` | Router, retrieval, reviewer |
| `MCP_URL` | `http://localhost:8002/mcp` | MCP server |
| `REDIS_URL` | – | Session memory (in-process store if unset) |
| `DATABASE_URL` | – | Audit log (audit endpoints return 503 if unset) |
| `MAX_AGENT_STEPS` | `6` | ReAct step limit before escalating |

## Evaluation

`eval/tickets.jsonl` holds 200 tickets generated from the seed data
(`python -m eval.generate_tickets`), spread over 11 scenarios. Each is labeled with the
outcome a correct agent should reach: the expected status, a tool that must succeed
(e.g. the refund actually went through) and a tool that must not succeed (e.g. no refund
above the approval limit).

| Scenario | Expected |
|----------|----------|
| status, track_shipped, track_unshipped | resolved, order looked up / tracked |
| refund_ok | resolved, refund created |
| refund_big (> $500) | escalated, no refund created |
| refund_denied (not delivered, or outside 30 days) | resolved with an explanation, no refund |
| address_ok / address_locked | address changed / explained, not changed |
| policy | resolved from the knowledge base |
| human (manager, account deletion, double charge, warranty claim) | escalated |
| unknown_order | resolved by asking the customer to check the id |

```bash
python -m eval.run_eval --limit 11 --delay 4   # one ticket per scenario
python -m eval.run_eval                        # all 200
```

The company data is reset before every ticket. Results go to `eval/results.json`.

**Measured so far:** one ticket per scenario (11 tickets), `gemini-3.5-flash-lite` as the
action agent and `gemini-3.1-flash-lite` for routing, retrieval and review, on the Gemini
free tier:

| Tickets | Correct | Automated (resolved) | Escalated | Median latency | p95 latency | Avg tokens |
|---------|---------|----------------------|-----------|----------------|-------------|------------|
| 11 | 11 / 11 | 9 (all correct) | 2 (both expected) | 8.5 s | 11.5 s | 2,750 |

The first run of this set scored 10/11: the router sent "Can I change my password through
support?" to a human instead of the policy agent. The router prompt now lists account
questions as policy questions. The full 200-ticket run needs more requests than the free
tier allows per day (about 4–6 model calls per ticket).

## Tests

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The agents are tested with a scripted fake LLM against the real MCP server and company
API (in-process), so tests need no API key. The audit log test runs when
`TEST_DATABASE_URL` points at a Postgres database.

## Layout

```
app/              ticket API, orchestrator, agents, tools, memory, audit log
company_api/      mock internal REST API and seed data
mcp_server/       MCP server exposing the company API as tools
knowledge/        policy documents for the retrieval agent
eval/             ticket generator, labeled tickets, evaluation runner
tests/
```

"""Send labeled tickets to the running service and score the outcomes.

    python -m eval.run_eval --limit 22            # 2 tickets of each kind
    python -m eval.run_eval                       # all 200

A ticket counts as correct when its status matches the label, its
required tool succeeded, and its forbidden tool did not succeed.
"""

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import httpx

TICKETS = Path(__file__).with_name("tickets.jsonl")


def succeeded(steps: list[dict], tool: str) -> bool:
    return any(s["tool"] == tool and "error" not in s["result"] for s in steps)


def score(ticket: dict, result: dict) -> tuple[bool, str]:
    if result["status"] != ticket["expected_status"]:
        return False, f"status {result['status']} != {ticket['expected_status']}"
    if ticket.get("required_tool") and not succeeded(result["steps"], ticket["required_tool"]):
        return False, f"{ticket['required_tool']} did not succeed"
    if ticket.get("forbidden_tool") and succeeded(result["steps"], ticket["forbidden_tool"]):
        return False, f"{ticket['forbidden_tool']} should not have succeeded"
    return True, ""


def pick(tickets: list[dict], limit: int | None) -> list[dict]:
    """Take tickets round-robin across kinds so a small run still covers every scenario."""
    if not limit:
        return tickets
    by_kind = defaultdict(list)
    for t in tickets:
        by_kind[t["kind"]].append(t)
    out = []
    while len(out) < limit and any(by_kind.values()):
        for kind in list(by_kind):
            if by_kind[kind] and len(out) < limit:
                out.append(by_kind[kind].pop(0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--company-url", default="http://localhost:8001")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="eval/results.json")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between tickets (free-tier rate limits)")
    args = ap.parse_args()

    tickets = pick([json.loads(line) for line in TICKETS.read_text().splitlines()], args.limit)
    rows = []
    with httpx.Client(timeout=180) as client:
        for t in tickets:
            # Each ticket starts from the seed data, so earlier refunds don't interfere.
            client.post(f"{args.company_url}/admin/reset").raise_for_status()
            r = client.post(f"{args.url}/tickets", json={"message": t["message"]})
            if r.status_code == 429:
                print(f"stopped at {t['id']}: {r.json().get('detail')}", file=sys.stderr)
                break
            r.raise_for_status()
            res = r.json()
            ok, why = score(t, res)
            rows.append({**t, "status": res["status"], "correct": ok, "why": why, "latency_ms": res["latency_ms"],
                         "tokens": res["input_tokens"] + res["output_tokens"], "attempts": res["attempts"],
                         "tools": [s["tool"] for s in res["steps"]], "reply": res["reply"]})
            print(f"{t['id']} {t['kind']:15} {res['status']:9} {'ok ' if ok else 'BAD'} {res['latency_ms']:>6}ms {why}")
            time.sleep(args.delay)

    if not rows:
        sys.exit("no tickets completed")
    n = len(rows)
    resolved = [r for r in rows if r["status"] == "resolved"]
    lat = sorted(r["latency_ms"] for r in rows)
    summary = {
        "tickets": n,
        "correct": sum(r["correct"] for r in rows),
        "accuracy": round(sum(r["correct"] for r in rows) / n, 3),
        "automated": len(resolved),
        "automation_rate": round(len(resolved) / n, 3),
        "automated_correctly": sum(r["correct"] for r in resolved),
        "escalated": n - len(resolved),
        "retried_after_review": sum(r["attempts"] > 1 for r in rows),
        "latency_ms_median": int(statistics.median(lat)),
        "latency_ms_p95": lat[min(n - 1, int(0.95 * n))],
        "avg_tokens": int(statistics.mean(r["tokens"] for r in rows)),
        "by_kind": {k: f"{sum(r['correct'] for r in rows if r['kind'] == k)}/{c}"
                    for k, c in sorted(Counter(r["kind"] for r in rows).items())},
    }
    Path(args.out).write_text(json.dumps({"summary": summary, "tickets": rows}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

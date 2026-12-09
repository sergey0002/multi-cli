"""SMART TEST 1 (standalone): coding-agent debugging session, ENGLISH.

40 turns, every tool output UNIQUE (different file / log / JSON each turn).
Checks the smart pipeline saves tokens WITHOUT losing the facts that
matter: a trace ID buried in the middle of a log, the one ERROR line,
a code identifier, a JSON detail, the root-cause sentence.

Run:  python tests/smart_test_1_coding.py
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import count_messages, smart_pipeline

random.seed(21)
WORDS = "payment refund ledger gateway webhook timeout retry idempotency invoice".split()


def uniq_log(n, error_line=None, error_at=125):
    lines = []
    for i in range(250):
        if error_line is not None and i == error_at:
            lines.append(error_line)
            continue
        lines.append(
            f"2026-11-28T10:{i % 60:02d}:{(i * 7) % 60:02d}Z worker-{i % 6} "
            f"{random.choice(['INFO', 'WARN'])} "
            f"{random.choice(WORDS)} id={n * 1000 + i} trace_id=tx{n:03d}-{i:04d} "
            f"latency_ms={random.randint(5, 900)}")
    return "\n".join(lines)


def uniq_code(n):
    lines = [f"# module {n} — service layer", "import logging", f"log = logging.getLogger('svc{n}')", ""]
    for i in range(60):
        lines.append(f"def handler_{n}_{i}(req):")
        lines.append(f"    # validates {random.choice(WORDS)} then calls downstream {n}")
        lines.append(f"    result = process_{i}(req, timeout={random.randint(5, 60)})")
        lines.append(f"    return {{'status': 'ok', 'n': {i}, 'svc': {n}}}")
        lines.append("")
    return "\n".join(lines)


def uniq_json(n):
    return json.dumps({"batch": n, "orders": [
        {"id": n * 100 + j, "total": round(random.random() * 500, 2),
         "sku": f"sku-{j}", "status": "failed" if j == 3 else "ok"}
        for j in range(40)]})


# Turn 12 is a log turn (12 % 3 == 0). The ERROR line sits at line 125 of 250
# — exactly where a blind head+tail cut would drop it.
ERROR_LINE = ("2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=12042 "
              "trace_id=tx012-0042 latency_ms=912")

FACTS = [
    "trace_id=tx012-0042",          # buried ERROR line, turn 12 log
    "def handler_7_0",              # first def of turn 7's file (representative code)
    "sku-3",                        # failed order in JSON, turn 5
    "root cause is the gateway timeout",  # assistant conclusion, turn 20
    "p99 exceeds 400ms",            # RAG fact, turn 11
]

msgs = [{"role": "system", "content": "You are FixBot, a senior debugging agent. Be concise."}]
for turn in range(40):
    msgs.append({"role": "user", "content": f"Turn {turn}: investigate batch {turn}, check the new errors."})
    if turn == 12:
        blob = uniq_log(turn, error_line=ERROR_LINE)
    elif turn % 3 == 0:
        blob = uniq_log(turn)
    elif turn % 3 == 1:
        blob = uniq_code(turn)
    else:
        blob = uniq_json(turn)
    msgs.append({"role": "tool", "content": blob})
    if turn == 11:
        msgs.append({"role": "tool", "content": "[retrieved] The runbook says to check the gateway first, "
                    "then the ledger, then escalate if p99 exceeds 400ms for five minutes."})
    if turn == 20:
        msgs.append({"role": "assistant",
                     "content": "The root cause is the gateway timeout after 30s; the ledger is fine."})
    else:
        msgs.append({"role": "assistant",
                     "content": f"Batch {turn} checked: errors cluster on worker-{turn % 6}."})

out, rep = smart_pipeline(msgs, query="gateway timeout trace", budget=4000, keep_recent=8)
joined = "\n".join(str(m.get("content", "")) for m in out)
kept = [f for f in FACTS if f in joined]
missing = [f for f in FACTS if f not in joined]

print("=== SMART TEST 1: coding session (40 turns, unique outputs) ===")
print(f"raw:            {rep['raw']} tokens")
print(f"stage0 cache:   {rep['stage0_cache_ws']} tokens")
print(f"stage1 smart:   {rep['stage1_smart_truncate']} tokens")
print(f"stage3 compact: {rep['stage3_compact']} tokens  (-{rep['saved_pct']}%)")
print(f"facts kept:     {len(kept)}/{len(FACTS)} -> {kept}")
print(f"facts missing:  {missing if missing else 'none'}")
ok = rep["saved_pct"] >= 30 and len(kept) >= 4
print("RESULT:", "PASS" if ok else "FAIL", "(need >=30% saved and >=4/5 facts)")
sys.exit(0 if ok else 1)

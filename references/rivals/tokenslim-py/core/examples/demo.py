"""End-to-end demo: audit a wasteful agent transcript, then slim it down.

Run from the repo root:
    PYTHONPATH=src python examples/demo.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import (
    TokenCache,
    audit,
    compact_history,
    count_messages,
    count_tokens,
    suggestions,
    truncate_text,
)

LOG = "\n".join("GET /api/v2/items?page={} -> 200 OK {{'count': 25, 'ms': 42}}".format(i) for i in range(300))

messages = [{"role": "system", "content": "You are a helpful API-debugging agent."}]
for turn in range(10):
    messages += [
        {"role": "user", "content": "Check the endpoint and tell me if latency is fine (turn {})".format(turn)},
        {"role": "tool", "content": LOG},  # same bulky dump every turn — the classic waste
        {"role": "assistant", "content": "Latency looks fine, p95 is 42ms."},
    ]

tools = [{"name": "fetch_log", "description": "Fetch server logs. " * 30}]

before = audit(messages, tools)
print("=== BEFORE ===")
print("total tokens:", before["total_tokens"])
print("by role:", before["by_role"])
print("waste: whitespace", before["whitespace_waste_tokens"],
      "| duplicate tool outputs:", before["duplicate_tool_outputs"])
print("tips:")
for s in suggestions(before):
    print(" -", s)

# 1. cache repeated tool calls (GPTCache idea)
cache = TokenCache()
for m in messages:
    if m["role"] == "tool" and cache.get(m["content"]) is None:
        cache.put(m["content"], "p95=42ms, all 200 OK")

# 2. truncate the remaining bulky tool outputs
for m in messages:
    if m["role"] == "tool":
        m["content"] = truncate_text(m["content"], max_tokens=50)

# 3. compact old history (MemGPT idea)
messages, _ = compact_history(messages, max_tokens=600, keep_recent=6)

after = audit(messages, tools)
print("\n=== AFTER ===")
print("total tokens:", after["total_tokens"])
saved = before["total_tokens"] - after["total_tokens"]
print("saved: {} tokens (-{:.0f}%)".format(saved, 100 * saved / before["total_tokens"]))
print("cache:", cache.stats())

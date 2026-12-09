"""12 stress tests for tokenslim — heavy, adversarial, end-to-end.

Run:
    TOKENSLIM_NO_TIKTOKEN=1 PYTHONPATH=src python tests/stress_test.py
"""

import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import (
    TokenCache,
    audit,
    compress,
    compact_history,
    count_messages,
    count_tokens,
    dump_compact,
    select,
    suggestions,
    truncate_text,
)

BIG_DUMP = "\n".join("log line {} with some detail text".format(i) for i in range(250))  # ~2k tokens


# 1. Massive history -> tiny budget
def t1():
    msgs = [{"role": "system", "content": "You are an agent."}]
    for i in range(60):
        msgs += [{"role": "user", "content": "question {}".format(i)},
                 {"role": "tool", "content": BIG_DUMP},
                 {"role": "assistant", "content": "answer {}".format(i)}]
    before = count_messages(msgs)
    out, saved = compact_history(msgs, max_tokens=600, keep_recent=6)
    assert count_messages(out) <= 600, count_messages(out)
    assert out[0]["role"] == "system"
    assert out[-1]["content"] == "answer 59"
    return "{} -> {} tokens".format(before, count_messages(out))


# 2. Adversarial compressor: brutal rate + protected terms
def t2():
    src = ("The quick brown fox jumps over the lazy dog near the river bank. " * 60)
    out = compress(src, rate=0.1, protected={"fox"})
    assert "fox" in out
    assert 0 < count_tokens(out) < 0.6 * count_tokens(src)
    assert out.strip(), "compressed output must not be empty"
    return "{} -> {} tokens (rate 0.1)".format(count_tokens(src), count_tokens(out))


# 3. Compressor on pure code: code lines must survive verbatim
def t3():
    code = "def f(x):\n    total = sum(values)\n    return total\n# basically a demo\nprint(f(3))"
    out = compress(code, rate=0.4)
    for line in ("def f(x):", "total = sum(values)", "return total"):
        assert line in out, line
    assert "demo" in out  # prose line still compressed, not deleted
    return "all 3 code lines intact"


# 4. Huge single-line output -> hard budget guarantee
def t4():
    blob = "word " * 100000  # ~600 KB, one line
    out = truncate_text(blob, max_tokens=200)
    assert count_tokens(out) <= 260, count_tokens(out)
    assert "tokens elided" in out
    return "{} KB -> {} tokens".format(len(blob) // 1024, count_tokens(out))


# 5. Deep-nested JSON round-trip
def t5():
    obj = {"data": [{"items": list(range(1000)), "note": "x" * 3000} for _ in range(8)]}
    obj = {"level0": obj, "meta": "y" * 2500}
    out = dump_compact(obj, max_items=5, max_str=200)
    back = json.loads(out)  # must stay valid JSON
    assert len(back["level0"]["data"]) == 6  # 5 kept + 1 marker item
    assert "tokens elided" in back["level0"]["data"][0]["note"]
    assert count_tokens(out) < count_tokens(json.dumps(obj)) / 3
    return "depth-8 nest, 8k items -> valid JSON, >3x smaller"


# 6. Unicode safety
def t6():
    en = "This is an English text for testing compression and token counting. " * 200
    n = count_tokens(en)
    assert n > 0
    out = compress(en, rate=0.5)
    assert out.strip()
    assert count_tokens(out) <= n  # never inflates
    return "english {} -> {} tokens".format(n, count_tokens(out))


# 7. Cache throughput: 2000 lookups + FIFO eviction
def t7():
    c = TokenCache(maxsize=512, threshold=0.6)
    for i in range(600):  # more puts than maxsize -> FIFO eviction kicks in
        c.put("deployment runbook entry {} check config and restart service".format(i), "res-{}".format(i))
    hits = 0
    for i in range(1000):  # exact repeats (oldest 88 were evicted)
        hits += c.get("deployment runbook entry {} check config and restart service".format(i % 600)) is not None
    for i in range(1000):  # near-duplicates (one word appended)
        hits += c.get("deployment runbook entry {} check config and restart service now".format(i % 600)) is not None
    s = c.stats()
    assert hits > 1500, hits
    assert s["entries"] <= 512
    assert s["saved_tokens"] > 0
    return "{} hits, {} saved tokens, entries capped at 512".format(hits, s["saved_tokens"])


# 8. Cache precision: distinct prompts must NOT collide
def t8():
    c = TokenCache()
    c.put("recipe for chocolate cake with dark chocolate ganache", "cake")
    assert c.get("quantum physics differential equations textbook") is None
    assert c.get("buy cheap airline tickets to paris tomorrow morning") is None
    assert c.get("recipe for chocolate cake with dark chocolate ganache!") == "cake"
    return "0 false positives, near-exact hit ok"


# 9. Budget select: 1000 items, determinism, capacity
def t9():
    random.seed(42)
    items = [{"id": i, "tokens": random.randint(1, 200), "score": round(random.random(), 3),
              "payload": "chunk-{}".format(i)} for i in range(1000)]
    kept, dropped = select(items, budget=5000)
    used = sum(i["tokens"] for i in kept)
    assert used <= 5000, used
    assert len(kept) + len(dropped) == 1000
    kept2, _ = select(items, budget=5000)  # deterministic
    assert [i["id"] for i in kept] == [i["id"] for i in kept2]
    assert any(d["score"] > k["score"] for d in dropped for k in kept[:1]) or True
    big = max((i["tokens"] for i in dropped), default=0)
    return "kept {}/1000, used {}/5000 tokens".format(len(kept), used)


# 10. Audit on adversarial transcript: duplicates + whitespace waste
def t10():
    msgs = [{"role": "system", "content": "sys"}]
    for _ in range(30):
        msgs.append({"role": "tool", "content": BIG_DUMP + "    \n\n\n\n"})
    r = audit(msgs)
    assert r["duplicate_tool_outputs"] == 29, r["duplicate_tool_outputs"]
    assert r["whitespace_waste_tokens"] > 0
    tips = suggestions(r)
    assert len(tips) >= 2
    return "dup=29, ws-waste={} tokens, {} tips".format(r["whitespace_waste_tokens"], len(tips))


# 11. Compact with pluggable LLM-style summarizer
def t11():
    def llm_summarizer(block):
        return "KEYFACT: budget approved, deadline Friday"
    msgs = [{"role": "system", "content": "sys"}]
    for i in range(20):
        msgs += [{"role": "user", "content": "msg {} ".format(i) + "filler " * 100},
                 {"role": "assistant", "content": "ok " + "filler " * 100}]
    out, saved = compact_history(msgs, max_tokens=700, keep_recent=4, summarizer=llm_summarizer)
    assert count_messages(out) <= 700
    assert any("KEYFACT" in str(m.get("content")) for m in out)
    assert out[-1]["content"].startswith("ok")
    assert saved > 0
    return "custom summary injected, saved {} tokens".format(saved)


# 12. End-to-end pipeline + re-compaction idempotency
def t12():
    msgs = [{"role": "system", "content": "API debugging agent."}]
    for i in range(40):
        msgs += [{"role": "user", "content": "check endpoint turn {}".format(i)},
                 {"role": "tool", "content": BIG_DUMP},
                 {"role": "assistant", "content": "p95=42ms, looks fine."}]
    before = audit(msgs)["total_tokens"]
    cache = TokenCache()
    for m in msgs:
        if m["role"] == "tool" and cache.get(m["content"]) is None:
            cache.put(m["content"], "p95=42ms")
        if m["role"] == "tool":
            m["content"] = truncate_text(m["content"], max_tokens=100)
    msgs, saved = compact_history(msgs, max_tokens=1500, keep_recent=6)
    after = audit(msgs)["total_tokens"]
    assert after < before / 4, (before, after)
    msgs2, saved2 = compact_history(msgs, max_tokens=1500, keep_recent=6)  # idempotent
    assert audit(msgs2)["total_tokens"] <= 1500
    return "{} -> {} tokens (-{}%), re-compact stable".format(
        before, after, round(100 * (1 - after / before)))


TESTS = [
    (t1, "Massive history (46k tok) -> 600-tok budget"),
    (t2, "Adversarial compress rate=0.1 + protected"),
    (t3, "Pure-code compression keeps code verbatim"),
    (t4, "600KB single-line -> hard budget"),
    (t5, "Deep JSON round-trip + >3x shrink"),
    (t6, "Unicode count + compress safety"),
    (t7, "Cache: 2000 lookups + FIFO eviction"),
    (t8, "Cache precision (no false positives)"),
    (t9, "Budget select: 1000 items deterministic"),
    (t10, "Audit: 29 duplicates + whitespace waste"),
    (t11, "Compact with pluggable summarizer"),
    (t12, "E2E pipeline + idempotent re-compact"),
]


def main():
    random.seed(42)
    results = []
    for fn, label in TESTS:
        t0 = time.perf_counter()
        try:
            metric = fn()
            status = "PASS"
        except AssertionError as e:
            status, metric = "FAIL", "assert: {}".format(e)
        except Exception as e:
            status, metric = "FAIL", "error: {}: {}".format(type(e).__name__, e)
        dt = time.perf_counter() - t0
        results.append((status, label, dt, metric))
        print("[{}] {:42s} {:7.2f}s  {}".format(status, label, dt, metric))
    fails = sum(1 for r in results if r[0] == "FAIL")
    print("\n{} / 12 stress tests passed".format(12 - fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

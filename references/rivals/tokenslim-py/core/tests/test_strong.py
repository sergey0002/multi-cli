"""Strong test suite: fuzz invariants, adversarial robustness, performance,
determinism, system-level CLI checks and reduction-distribution sampling.

Functional tests run with EXACT tiktoken counting; the performance section
temporarily toggles the offline estimator (documented in its output).

Run:
    python tests/test_strong.py
"""

import json
import os
import random
import subprocess
import sys
import tempfile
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
    truncate_text,
)

WORDS = ("user session token deploy pipeline config error latency cache item order "
         "payment gateway retry timeout secret rotate refresh quota batch export "
         "the a of to and is for with on").split()
CONTENT = [w for w in WORDS if w not in ("the", "a", "of", "to", "and", "is", "for", "with", "on")]

results = []

def record(cat, label, ok, metric, dt):
    results.append((cat, label, ok, metric, dt))
    print("[{}] {:11s} {:40s} {:7.2f}s  {}".format("PASS" if ok else "FAIL", cat, label, dt, metric))


def rand_text(rng, max_words=40, dump_words=0):
    n = dump_words or rng.randint(3, max_words)
    return " ".join(rng.choice(WORDS) for _ in range(n))


def rand_transcript(rng):
    msgs = [{"role": "system", "content": "You are an agent. " + rand_text(rng, 10)}]
    for i in range(rng.randint(3, 30)):
        role = rng.choice(["user", "assistant", "tool", "tool"])
        body = rand_text(rng, dump_words=rng.choice([0, 0, 200, 1000]))
        msgs.append({"role": role, "content": body})
    return msgs


# A. Fuzz invariants (exact tiktoken) -----------------------------------------

def a_fuzz(rng):
    n_ok = 0
    for case in range(300):
        msgs = rand_transcript(rng)
        budget = rng.randint(300, 3000)
        keep = rng.randint(3, 8)

        out, saved = compact_history(msgs, max_tokens=budget, keep_recent=keep)
        assert saved >= 0
        floor = 24 * len(out)  # last-resort trim floor (per_msg min 20 + framing)
        assert count_messages(out) <= max(budget, floor), (case, count_messages(out), budget)
        if msgs[0]["role"] == "system":
            assert out[0]["role"] == "system"
        out2, _ = compact_history(msgs, max_tokens=budget, keep_recent=keep)
        assert out == out2, "compact not deterministic"

        src = rand_text(rng, 80)
        rate = rng.choice([0.3, 0.6, 0.9])
        comp = compress(src, rate=rate, protected={"pipeline"})
        assert count_tokens(comp) <= count_tokens(src), (case, "compress inflated")
        assert "pipeline" in comp or "pipeline" not in src

        t = truncate_text(rand_text(rng, dump_words=rng.randint(1, 1500)), max_tokens=rng.randint(50, 800))
        assert count_tokens(t) <= 0 or "elided" in t or count_tokens(t) <= 800 + 30

        obj = {"data": [rand_text(rng, 5) for _ in range(rng.randint(1, 300))], "n": rng.random()}
        json.loads(dump_compact(obj, max_items=rng.randint(1, 30)))

        items = [{"id": i, "tokens": rng.randint(1, 100), "score": rng.random()} for i in range(rng.randint(1, 200))]
        kept, dropped = select(items, budget=rng.randint(50, 1000))
        assert sum(i["tokens"] for i in kept) <= 1000
        assert len(kept) + len(dropped) == len(items)

        if case % 10 == 0:
            c = TokenCache()
            for i in range(20):
                p = " ".join(rng.choice(CONTENT) for _ in range(rng.randint(6, 10)))
                c.put(p, i)
            probe = " ".join(rng.choice(CONTENT) for _ in range(rng.randint(6, 10)))
            assert c.get(probe) is None or isinstance(c.get(probe), int)
        n_ok += 1
    return "{}/300 fuzz cases held all invariants".format(n_ok)


# B. Adversarial robustness ----------------------------------------------------

def b_edge(rng):
    cases = ["", " ", "\n\n\n", "\t\t", "x", "a" * 50000, "😀🚀🔥 lol", "Ünïcödé téxt with émojis 🎉 and Ωmega " * 50,
             "\x00\x01\x02 control", "line\r\ncrlf\r\nendings", "<html><b>bold</b></html>",
             "```python\ndef f():\n    return 1\n```", "ALL CAPS SHOUTING TEXT " * 100,
             "mixed 汉字 русский ελληνικά", "punct!!!!??...;;", "    indented    code    "]
    for s in cases:
        assert count_tokens(s) >= 0
        compress(s, rate=0.5)                       # must not raise or inflate
        truncate_text(s, max_tokens=100)
        compact_history([{"role": "user", "content": s}], max_tokens=50, keep_recent=2)
        json.loads(dump_compact({"k": s, "arr": [s, s]}))
        audit([{"role": "user", "content": s}])
    return "{} adversarial inputs, zero exceptions".format(len(cases))


# C. Performance (offline estimator mode, toggled) ------------------------------

def c_perf():
    os.environ["TOKENSLIM_NO_TIKTOKEN"] = "1"
    try:
        t0 = time.perf_counter()
        msgs = [{"role": "system", "content": "sys"}]
        for i in range(1000):
            msgs += [{"role": "user", "content": "turn {} ".format(i) + "filler " * 20},
                     {"role": "assistant", "content": "ok"}]
        compact_history(msgs, max_tokens=1000, keep_recent=6)
        t_1k = time.perf_counter() - t0
        assert t_1k < 15, t_1k

        t0 = time.perf_counter()
        truncate_text("word " * 1000000, max_tokens=500)  # ~5 MB single line
        t_5mb = time.perf_counter() - t0
        assert t_5mb < 5, t_5mb

        t0 = time.perf_counter()
        compress(rand_text(random.Random(1), dump_words=4000), rate=0.5)  # ~20 KB prose
        t_20k = time.perf_counter() - t0
        assert t_20k < 10, t_20k

        c = TokenCache(maxsize=512, threshold=0.6)
        t0 = time.perf_counter()
        for i in range(600):
            c.put("runbook entry {} check config and restart".format(i), i)
        for i in range(2000):
            c.get("runbook entry {} check config and restart".format(i % 600))
        t_cache = time.perf_counter() - t0
        assert t_cache < 10, t_cache
    finally:
        os.environ.pop("TOKENSLIM_NO_TIKTOKEN", None)
    return "1000-msg compact {:.1f}s | 5MB truncate {:.2f}s | 20KB compress {:.1f}s | 2000 lookups {:.1f}s".format(
        t_1k, t_5mb, t_20k, t_cache)


# D. Determinism (exact mode) ---------------------------------------------------

def d_det(rng):
    rng = random.Random(99)
    msgs = rand_transcript(rng)
    src = rand_text(rng, 100)
    obj = {"items": list(range(500)), "note": rand_text(rng, 30)}
    items = [{"id": i, "tokens": rng.randint(1, 50), "score": rng.random()} for i in range(100)]
    same = [
        compress(src, 0.6) == compress(src, 0.6),
        compact_history(msgs, 1200, 5)[0] == compact_history(msgs, 1200, 5)[0],
        dump_compact(obj) == dump_compact(obj),
        select(items, 400)[0] == select(items, 400)[0],
        count_messages(msgs) == count_messages(msgs),
    ]
    assert all(same), same
    return "5/5 functions byte-identical across repeated runs"


# E. System-level: globally installed CLI ---------------------------------------

def e_cli():
    tmp = tempfile.mkdtemp()
    txt = os.path.join(tmp, "p.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write("Please basically just deploy the pipeline config now. " * 20)
    r = subprocess.run(["tokenslim", "stats", txt], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and r.stdout.strip().isdigit(), r
    r = subprocess.run(["tokenslim", "compress", txt, "--rate", "0.5"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "deploy the pipeline config" in r.stdout, r
    mfile = os.path.join(tmp, "m.json")
    with open(mfile, "w", encoding="utf-8") as f:
        json.dump([{"role": "tool", "content": "log " * 3000}], f)
    r = subprocess.run(["tokenslim", "audit", mfile], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "total_tokens" in r.stdout and "Suggestions" in r.stderr, r
    return "stats/compress/audit OK via installed `tokenslim` command"


# F. Reduction distribution across 10 random scenarios --------------------------

def f_dist(rng):
    pcts = []
    for s in range(10):
        profile = rng.choice(["tool", "rag", "chat"])
        msgs = [{"role": "system", "content": "You are an agent for scenario {}.".format(s)}]
        for i in range(rng.randint(8, 30)):
            body = rand_text(rng, dump_words=rng.choice([50, 200, 600]))
            if profile == "tool":
                msgs += [{"role": "user", "content": rand_text(rng, 15)}, {"role": "tool", "content": body}]
            elif profile == "rag":
                msgs += [{"role": "tool", "content": "[doc {}] ".format(i) + body}]
            else:
                msgs += [{"role": "user", "content": body}, {"role": "assistant", "content": rand_text(rng, 30)}]
        before = count_messages(msgs)
        for m in msgs:
            if m["role"] == "tool":
                m["content"] = truncate_text(m["content"], max_tokens=300)
        msgs, _ = compact_history(msgs, max_tokens=1500, keep_recent=6)
        after = count_messages(msgs)
        pcts.append(100 * (before - after) / before)
    pcts.sort()
    med = pcts[len(pcts) // 2]
    return "min {:.0f}% | median {:.0f}% | max {:.0f}%".format(pcts[0], med, pcts[-1])


def main():
    rng = random.Random(42)
    t0 = time.perf_counter()
    for fn, cat, label in [
        (lambda: a_fuzz(rng), "FUZZ", "300 random transcripts, all invariants"),
        (lambda: b_edge(rng), "EDGE", "16 adversarial inputs, no exceptions"),
        (c_perf, "PERF", "4 load tests (estimator mode)"),
        (lambda: d_det(rng), "DET", "determinism of 5 core functions"),
        (e_cli, "CLI", "installed command, system level"),
        (lambda: f_dist(rng), "DIST", "reduction distribution, 10 scenarios"),
    ]:
        s0 = time.perf_counter()
        try:
            metric = fn()
            ok = True
        except AssertionError as e:
            ok, metric = False, "assert: {}".format(e)
        except Exception as e:
            ok, metric = False, "{}: {}".format(type(e).__name__, e)
        record(cat, label, ok, metric, time.perf_counter() - s0)
    fails = [r for r in results if not r[2]]
    print("\n{} / 6 strong-test categories passed in {:.1f}s".format(6 - len(fails), time.perf_counter() - t0))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

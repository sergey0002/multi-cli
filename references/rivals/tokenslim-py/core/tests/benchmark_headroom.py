"""HONEST head-to-head benchmark: TokenSlim smart_pipeline vs Headroom.

Same inputs, same token counter (tiktoken via tokenslim.count_messages),
same fact-recall check (exact substring). No cherry-picking: Headroom runs
with its documented defaults (compress(messages, model="gpt-4o")), TokenSlim
runs with the exact settings of its own smart tests.

Fixtures are copied VERBATIM from tests/smart_test_1/3_coding|rag.py
(same seeds, same builder code, same call order) so the inputs are identical
to the ones TokenSlim was already tested on. The smart test files cannot be
imported (they run the pipeline and sys.exit() at module level).

Headroom is installed in ~/workspace/headroom-test-venv (headroom-ai 0.45.0).
Run with the tiktoken venv and that venv's site-packages on the path:

    PYTHONPATH=src:/home/hatch/workspace/headroom-test-venv/lib/python3.12/site-packages \\
        ~/workspace/tk-venv/bin/python tests/benchmark_headroom.py

Headroom's own tokens_before/after are printed for reference, but the
comparison uses ONE counter (tokenslim, tiktoken cl100k) for both tools.

Sensitivity check: after the defaults run, Headroom is also run with an
AGGRESSIVE config (target_ratio=0.2, min_tokens_to_compress=50,
compress_user_messages=True, protect_recent=0) to test whether the defaults
are what hold it back. A model_limit sweep was tried first and REMOVED:
in a fresh process, model_limit=4000 on fixture 1 returned byte-identical
output to the defaults (57,111 tokens), i.e. model_limit does not change
library-mode output for these inputs — reporting it as a "same budget"
column would have been misleading.
"""

import copy
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import count_messages, smart_pipeline

import headroom  # noqa: E402  (installed in ~/workspace/headroom-test-venv)


# ===========================================================================
# Fixture 1 — coding session, 40 turns, unique outputs (from smart_test_1)
# ===========================================================================

def build_test1():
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

    ERROR_LINE = ("2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=12042 "
                  "trace_id=tx012-0042 latency_ms=912")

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

    facts = [
        "trace_id=tx012-0042",
        "def handler_7_0",
        "sku-3",
        "root cause is the gateway timeout",
        "p99 exceeds 400ms",
    ]
    return msgs, facts, dict(query="gateway timeout trace", budget=4000, keep_recent=8)


# ===========================================================================
# Fixture 2 — RAG session, 12 chunks, 2 answer it (from smart_test_3)
# ===========================================================================

def build_test2():
    QUESTION = "What is the p99 latency of the checkout service and what causes it?"

    ANSWER_1 = ("[retrieved doc 3] Checkout service p99 latency is 412ms. The root cause is "
                "the gateway timeout after 30 seconds on the payment provider, which forces "
                "retries and queues requests behind the slow call.")
    ANSWER_2 = ("[retrieved doc 7] Checkout p99 was 118ms last month and rose to 412ms after "
                "the gateway migration on November 3. The gateway timeout is the direct cause.")

    DISTRACTORS = [
        "[retrieved doc 0] The search service indexes 12 million products nightly. Reindexing takes 41 minutes.",
        "[retrieved doc 1] User profile pictures are stored in S3 with a CDN in front. Cache TTL is 24 hours.",
        "[retrieved doc 2] The email service sends 800 thousand messages a day. Bounce rate is 0.4 percent.",
        "[retrieved doc 4] Inventory counts are synced every 15 minutes from the warehouse system.",
        "[retrieved doc 5] The recommendation engine retrains weekly on 3 months of click data.",
        "[retrieved doc 6] Support tickets average 4.2 hours to first response on weekdays.",
        "[retrieved doc 8] The mobile app is 48 MB. Crash-free sessions are at 99.7 percent.",
        "[retrieved doc 9] Database backups run at 02:00 UTC and take 22 minutes for 900 GB.",
        "[retrieved doc 10] The pricing service caches exchange rates for 60 seconds.",
        "[retrieved doc 11] Feature flags roll out to 5 percent of users first, then 25 percent.",
    ]

    chunks = [DISTRACTORS[0], DISTRACTORS[1], ANSWER_1, DISTRACTORS[2], ANSWER_2] + DISTRACTORS[3:]

    msgs = [{"role": "system", "content": "You are a research agent. Answer from the retrieved docs."}]
    msgs.append({"role": "user", "content": QUESTION})
    for c in chunks:
        msgs.append({"role": "tool", "content": c})
    msgs.append({"role": "assistant", "content": "Checking the retrieved docs for the checkout p99 number."})
    for turn in range(15):
        msgs.append({"role": "user", "content": f"Follow-up {turn}: any update on the checkout latency?"})
        msgs.append({"role": "tool", "content": DISTRACTORS[turn % len(DISTRACTORS)] + " " + "filler detail. " * 40})
        msgs.append({"role": "assistant", "content": f"Still investigating, turn {turn}."})
    msgs.append({"role": "user", "content": "So what is the checkout p99 and its cause, in one line?"})
    msgs.append({"role": "assistant", "content": "Checkout p99 is 412ms, caused by the gateway timeout after 30 seconds."})

    facts = ["412ms", "gateway timeout"]
    extra = {"answer_chunks": [ANSWER_1, ANSWER_2]}
    return msgs, facts, dict(query=QUESTION, budget=2500, keep_recent=6), extra


# ===========================================================================
# Runners
# ===========================================================================

def run_tokenslim(msgs, params):
    t0 = time.perf_counter()
    out, rep = smart_pipeline(copy.deepcopy(msgs), **params)
    return out, count_messages(out), time.perf_counter() - t0, rep


def run_headroom(msgs):
    t0 = time.perf_counter()
    res = headroom.compress(copy.deepcopy(msgs), model="gpt-4o")
    return res.messages, count_messages(res.messages), time.perf_counter() - t0, res


def run_headroom_aggressive(msgs):
    t0 = time.perf_counter()
    res = headroom.compress(copy.deepcopy(msgs), model="gpt-4o",
                            target_ratio=0.2, min_tokens_to_compress=50,
                            compress_user_messages=True, protect_recent=0)
    return res.messages, count_messages(res.messages), time.perf_counter() - t0, res


def fact_recall(out_msgs, facts):
    joined = "\n".join(str(m.get("content", "")) for m in out_msgs)
    kept = [f for f in facts if f in joined]
    return kept, [f for f in facts if f not in joined]


def main():
    print("headroom-ai version:", getattr(headroom, "__version__", "unknown"))
    print("Token counting: tiktoken (tokenslim.count_messages) for BOTH tools.")
    print("Headroom call: compress(messages, model='gpt-4o') — documented defaults.")
    print("TokenSlim call: smart_pipeline(...) with each smart test's own settings.\n")

    fixtures = [
        ("1 — coding session (40 turns, buried ERROR line)", build_test1, None),
        ("2 — RAG session (12 chunks, 2 answer it)", build_test2, "rag"),
    ]
    summary = []

    for label, builder, kind in fixtures:
        built = builder()
        msgs, facts, params = built[0], built[1], built[2]
        extra = built[3] if len(built) > 3 else {}
        raw = count_messages(msgs)
        print("=" * 78)
        print(f"FIXTURE {label}")
        print(f"raw: {raw} tokens, {len(msgs)} messages, {len(facts)} tracked facts")

        # --- TokenSlim ---
        ts_out, ts_after, ts_secs, ts_rep = run_tokenslim(msgs, params)
        ts_kept, ts_missing = fact_recall(ts_out, facts)
        ts_pct = 100 * (raw - ts_after) / raw
        print(f"\n  TokenSlim smart_pipeline  ({ts_secs:.1f}s):")
        print(f"    tokens: {raw} -> {ts_after}  (-{ts_pct:.1f}%)")
        print(f"    facts kept: {len(ts_kept)}/{len(facts)}  missing: {ts_missing if ts_missing else 'none'}")

        # --- Headroom (defaults) ---
        hr_out, hr_after, hr_secs, hr_res = run_headroom(msgs)
        hr_kept, hr_missing = fact_recall(hr_out, facts)
        hr_pct = 100 * (raw - hr_after) / raw
        print(f"\n  Headroom compress defaults ({hr_secs:.1f}s):")
        print(f"    tokens: {raw} -> {hr_after}  (-{hr_pct:.1f}%)   [headroom's own count: "
              f"{hr_res.tokens_before} -> {hr_res.tokens_after}]")
        print(f"    facts kept: {len(hr_kept)}/{len(facts)}  missing: {hr_missing if hr_missing else 'none'}")
        print(f"    transforms: {hr_res.transforms_applied[:6]}")

        # --- Headroom, aggressive config (sensitivity check) ---
        try:
            hr2_out, hr2_after, hr2_secs, hr2_res = run_headroom_aggressive(msgs)
            hr2_kept, hr2_missing = fact_recall(hr2_out, facts)
            hr2_pct = 100 * (raw - hr2_after) / raw
            print(f"\n  Headroom compress, AGGRESSIVE config ({hr2_secs:.1f}s):")
            print(f"    tokens: {raw} -> {hr2_after}  (-{hr2_pct:.1f}%)")
            print(f"    facts kept: {len(hr2_kept)}/{len(facts)}  missing: {hr2_missing if hr2_missing else 'none'}")
            print(f"    transforms: {hr2_res.transforms_applied[:6]}")
        except Exception as e:  # noqa: BLE001 — report, don't hide
            hr2_after, hr2_pct, hr2_kept, hr2_missing = None, None, [], facts
            print(f"\n  Headroom compress, AGGRESSIVE config: FAILED — {type(e).__name__}: {e}")

        if kind == "rag":
            for name, out in (("TokenSlim", ts_out), ("Headroom", hr_out)):
                joined = "\n".join(str(m.get("content", "")) for m in out)
                verb = [a for a in extra["answer_chunks"] if a in joined]
                print(f"    [{name}] answer chunk survived verbatim: {len(verb)}/2")

        summary.append((label, raw, ts_after, ts_pct, len(ts_kept), len(facts),
                        hr_after, hr_pct, len(hr_kept),
                        hr2_after, hr2_pct, len(hr2_kept) if hr2_after is not None else None))

    print("\n" + "=" * 78)
    print("SUMMARY (same tiktoken counter for both)")
    print(f"{'fixture':<46} {'raw':>8} {'TSlim':>8} {'save%':>6} {'facts':>5} | "
          f"{'HR':>8} {'save%':>6} {'facts':>5} | {'HR-aggr':>8} {'save%':>6} {'facts':>5}")
    for (label, raw, ts_after, ts_pct, ts_f, n_f, hr_after, hr_pct, hr_f,
         hr2_after, hr2_pct, hr2_f) in summary:
        hr2_s = f"{hr2_after:>8}" if hr2_after is not None else "    FAIL"
        hr2_p = f"{hr2_pct:>6.1f}" if hr2_pct is not None else "     -"
        hr2_f_s = f"{hr2_f:>5}" if hr2_f is not None else "    -"
        print(f"{label[:46]:<46} {raw:>8} {ts_after:>8} {ts_pct:>6.1f} {ts_f}/{n_f} | "
              f"{hr_after:>8} {hr_pct:>6.1f} {hr_f}/{n_f} | {hr2_s} {hr2_p} {hr2_f_s}")


if __name__ == "__main__":
    main()

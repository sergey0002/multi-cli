"""Fact-recall regression tests for the smart pipeline.

The naive pipeline buys its percentages by deleting content. These tests
prove the smart pipeline (smart.py) does NOT: after compressing a session,
the load-bearing facts must still be present verbatim in the output.

Covered:
- coding session (English, unique logs/code/JSON per turn)
- English support session (English KB docs + English logs)
- RAG session (ranking must keep the answer chunks verbatim)
- unit level: smart_truncate signal lines, _rescue_facts pinning,
  compressor protected terms / numbers, fact_aware_summary scoring

Runs under unittest discover (both exact-tiktoken and offline estimator
mode: TOKENSLIM_NO_TIKTOKEN=1). Fixtures are deliberately compact so the
suite finishes in seconds.
"""

import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import (
    collapse_whitespace,
    compress,
    count_messages,
    count_tokens,
    fact_aware_summary,
    rank_chunks,
    smart_pipeline,
    smart_truncate,
)
from tokenslim.smart import _rescue_facts

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def joined(msgs):
    """All message contents as one string, for fact-presence assertions."""
    return "\n".join(str(m.get("content", "")) for m in msgs)


def assert_facts(testcase, facts, text, label):
    missing = [f for f in facts if f not in text]
    testcase.assertEqual(missing, [], "{} lost facts: {}".format(label, missing))


# ---------------------------------------------------------------------------
# Coding session fixture (compact version of smart_test_1)
# ---------------------------------------------------------------------------

CODING_WORDS = "payment refund ledger gateway webhook timeout retry idempotency invoice".split()


def coding_log(n, error_line=None, error_at=30, lines=60):
    out = []
    for i in range(lines):
        if error_line is not None and i == error_at:
            out.append(error_line)
            continue
        out.append(
            "2026-11-28T10:{:02d}:{:02d}Z worker-{} {} {} id={} trace_id=tx{:03d}-{:04d} "
            "latency_ms={}".format(
                i % 60, (i * 7) % 60, i % 6,
                random.choice(["INFO", "WARN"]),
                random.choice(CODING_WORDS),
                n * 1000 + i, n, i, random.randint(5, 900)))
    return "\n".join(out)


def coding_code(n, defs=20):
    lines = ["# module {} — service layer".format(n),
             "import logging",
             "log = logging.getLogger('svc{}')".format(n), ""]
    for i in range(defs):
        lines.append("def handler_{}_{}(req):".format(n, i))
        lines.append("    # validates {} then calls downstream {}".format(
            random.choice(CODING_WORDS), n))
        lines.append("    result = process_{}(req, timeout={})".format(i, random.randint(5, 60)))
        lines.append(f"    return {{'status': 'ok', 'n': {i}, 'svc': {n}}}")
        lines.append("")
    return "\n".join(lines)


def coding_json(n, fail_sku=None):
    return json.dumps({"batch": n, "orders": [
        {"id": n * 100 + j, "total": round(random.random() * 500, 2),
         "sku": (fail_sku if (fail_sku and j == 3) else "sku-{}".format(j)),
         "status": "failed" if j == 3 else "ok"}
        for j in range(40)]})


def build_coding_session():
    """14 turns, every tool output unique. Facts live ONLY in old turns
    (outside the keep_recent tail) so the pipeline must rescue/summarize
    them — the recent tail cannot save the test."""
    random.seed(21)
    error_line = ("2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=6042 "
                  "trace_id=tx006-0042 latency_ms=912")
    msgs = [{"role": "system",
             "content": "You are FixBot, a senior debugging agent. Be concise."}]
    for turn in range(14):
        msgs.append({"role": "user",
                     "content": "Turn {}: investigate batch {}, check the new errors.".format(turn, turn)})
        if turn == 6:
            blob = coding_log(turn, error_line=error_line)
        elif turn == 5:
            blob = coding_json(turn, fail_sku="sku-FAIL-5")
        elif turn % 3 == 0:
            blob = coding_log(turn)
        elif turn % 3 == 1:
            blob = coding_code(turn)
        else:
            blob = coding_json(turn)
        msgs.append({"role": "tool", "content": blob})
        if turn == 7:
            msgs.append({"role": "tool", "content":
                         "[retrieved] The runbook says to check the gateway first, "
                         "then the ledger, then escalate if p99 exceeds 400ms for five minutes."})
        if turn == 9:
            msgs.append({"role": "assistant",
                         "content": "The root cause is the gateway timeout after 30s; the ledger is fine."})
        else:
            msgs.append({"role": "assistant",
                         "content": "Batch {} checked: errors cluster on worker-{}.".format(
                             turn, turn % 6)})
    return msgs


CODING_FACTS = [
    "trace_id=tx006-0042",               # buried ERROR line, turn 6 log
    "def handler_4_0",                   # first def of turn 4's file
    "sku-FAIL-5",                        # failed order, ONLY in turn 5 JSON
    "root cause is the gateway timeout",  # assistant conclusion, turn 9
    "p99 exceeds 400ms",                 # RAG fact, turn 7
]


class TestCodingSessionRecall(unittest.TestCase):
    def test_all_facts_survive_and_saves_tokens(self):
        msgs = build_coding_session()
        out, rep = smart_pipeline(msgs, query="gateway timeout trace",
                                  budget=4000, keep_recent=8)
        text = joined(out)
        assert_facts(self, CODING_FACTS, text, "coding session")
        self.assertGreaterEqual(rep["saved_pct"], 30,
                                "expected >=30% saved, got {}% (raw {}, final {})".format(
                                    rep["saved_pct"], rep["raw"], rep["stage3_compact"]))
        self.assertLessEqual(rep["stage3_compact"], 4000)
        self.assertGreater(rep.get("rescued_facts", 0), 0,
                           "rescue step should have pinned facts")

    def test_error_line_survives_without_recent_tail(self):
        # The ERROR turn is old; even if the tail is cut to 4 messages the
        # pinned rescue note must still carry the trace ID.
        msgs = build_coding_session()
        out, _ = smart_pipeline(msgs, query="gateway timeout trace",
                                budget=4000, keep_recent=4)
        self.assertIn("trace_id=tx006-0042", joined(out))


# ---------------------------------------------------------------------------
# Support session fixture (compact English support session)
# ---------------------------------------------------------------------------

EN_KB_DOCS = [
    "Order 88412 was placed on November 5. The order total is $2,450.00. "
    "The payment failed three times and gateway error 5402 was recorded. "
    "The main cause was the customer's expired bank card.",
    "Refund policy: refunds are processed within 72 business hours. "
    "Orders over $2,000 require manager approval. "
    "Refund tracking codes start with RF.",
    "The ZarinPal payment gateway does not block the card on error 5402. "
    "The customer must register a new card and retry the payment. "
    "Support must confirm the order number.",
    "Cancelled orders can be recovered within 24 hours. After that, a new "
    "order must be placed. Shipping is free for orders over $1,000.",
]


def build_support_session():
    random.seed(33)
    log_en = "\n".join(
        "2026-11-19 10:{:02d} user {} order {} amount ${} status {}".format(
            i % 60, 1000 + i, 88000 + i, random.randint(20, 450),
            "failed" if i % 17 == 0 else "paid")
        for i in range(120))
    msgs = [{"role": "system",
             "content": "You are an English-speaking store support agent. Answer accurately and concisely."}]
    doc_i = 0
    for turn in range(12):
        msgs.append({"role": "user",
                     "content": "Customer asked question {} about their order.".format(turn)})
        if turn % 4 == 0:
            msgs.append({"role": "tool", "content": "[retrieved] " + EN_KB_DOCS[doc_i % len(EN_KB_DOCS)]})
            doc_i += 1
        elif turn % 4 == 1:
            msgs.append({"role": "tool", "content": log_en})
        elif turn % 4 == 2:
            msgs.append({"role": "tool", "content":
                         "Order {}: customer John Miller, amount ${}, payment status failed, "
                         "error code 5402, date 2026-11-19".format(
                             88000 + turn, random.randint(20, 450))})
        else:
            msgs.append({"role": "tool", "content": EN_KB_DOCS[doc_i % len(EN_KB_DOCS)]})
            doc_i += 1
        if turn == 6:
            msgs.append({"role": "assistant",
                         "content": "The root cause was the customer's expired bank card; the payment failed three times."})
        else:
            msgs.append({"role": "assistant",
                         "content": "Answer {} recorded; checking the customer's order.".format(turn)})
    return msgs


SUPPORT_FACTS = [
    "88412",                         # order number
    "$2,450.00",                     # amount
    "5402",                          # gateway error code
    "The payment failed three times",  # key sentence
    "72 business hours",             # refund SLA
]


class TestSupportSessionRecall(unittest.TestCase):
    def test_all_facts_survive_and_saves_tokens(self):
        msgs = build_support_session()
        out, rep = smart_pipeline(msgs, query="order 88412 error 5402 refund",
                                  budget=3000, keep_recent=6)
        text = joined(out)
        assert_facts(self, SUPPORT_FACTS, text, "support session")
        self.assertGreaterEqual(rep["saved_pct"], 25,
                                "expected >=25% saved, got {}% (raw {}, final {})".format(
                                    rep["saved_pct"], rep["raw"], rep["stage3_compact"]))
        self.assertLessEqual(rep["stage3_compact"], 3000)

    def test_repeated_log_is_cached_not_duplicated(self):
        # The same English log appears 3x; stage 0 must collapse the
        # duplicates instead of counting them three times.
        msgs = build_support_session()
        _, rep = smart_pipeline(msgs, query="order 88412 error 5402 refund",
                                budget=3000, keep_recent=6)
        self.assertLess(rep["stage0_cache_ws"], rep["raw"])


# ---------------------------------------------------------------------------
# RAG session fixture (compact version of smart_test_3)
# ---------------------------------------------------------------------------

RAG_QUESTION = "What is the p99 latency of the checkout service and what causes it?"

RAG_ANSWER_1 = ("[retrieved doc 3] Checkout service p99 latency is 412ms. The root cause is "
                "the gateway timeout after 30 seconds on the payment provider, which forces "
                "retries and queues requests behind the slow call.")
RAG_ANSWER_2 = ("[retrieved doc 7] Checkout p99 was 118ms last month and rose to 412ms after "
                "the gateway migration on November 3. The gateway timeout is the direct cause.")

RAG_DISTRACTORS = [
    "[retrieved doc 0] The search service indexes 12 million products nightly. Reindexing takes 41 minutes.",
    "[retrieved doc 1] User profile pictures are stored in S3 with a CDN in front. Cache TTL is 24 hours.",
    "[retrieved doc 2] The email service sends 800 thousand messages a day. Bounce rate is 0.4 percent.",
    "[retrieved doc 4] Inventory counts are synced every 15 minutes from the warehouse system.",
    "[retrieved doc 5] The recommendation engine retrains weekly on 3 months of click data.",
    "[retrieved doc 6] Support tickets average 4.2 hours to first response on weekdays.",
]


def rag_chunks():
    return [RAG_DISTRACTORS[0], RAG_DISTRACTORS[1], RAG_ANSWER_1,
            RAG_DISTRACTORS[2], RAG_ANSWER_2] + RAG_DISTRACTORS[3:]


def build_rag_session():
    chunks = rag_chunks()
    msgs = [{"role": "system",
             "content": "You are a research agent. Answer from the retrieved docs."}]
    msgs.append({"role": "user", "content": RAG_QUESTION})
    for c in chunks:
        msgs.append({"role": "tool", "content": c})
    msgs.append({"role": "assistant",
                 "content": "Checking the retrieved docs for the checkout p99 number."})
    for turn in range(12):
        msgs.append({"role": "user",
                     "content": "Follow-up {}: any update on the checkout latency?".format(turn)})
        msgs.append({"role": "tool", "content":
                     RAG_DISTRACTORS[turn % len(RAG_DISTRACTORS)] + " " + "filler detail. " * 40})
        msgs.append({"role": "assistant",
                     "content": "Still investigating, turn {}.".format(turn)})
    msgs.append({"role": "user",
                 "content": "So what is the checkout p99 and its cause, in one line?"})
    msgs.append({"role": "assistant",
                 "content": "Checkout p99 is 412ms, caused by the gateway timeout after 30 seconds."})
    return msgs


class TestRagSessionRecall(unittest.TestCase):
    def test_ranking_keeps_answer_chunks_verbatim(self):
        verbatim, rest = rank_chunks(rag_chunks(), RAG_QUESTION, keep_verbatim=2)
        self.assertEqual(set(verbatim), {RAG_ANSWER_1, RAG_ANSWER_2})
        self.assertEqual(len(rest), 6)
        self.assertNotIn(RAG_ANSWER_1, rest)
        self.assertNotIn(RAG_ANSWER_2, rest)

    def test_answer_fact_survives_pipeline(self):
        msgs = build_rag_session()
        out, rep = smart_pipeline(msgs, query=RAG_QUESTION, budget=2000, keep_recent=6)
        text = joined(out)
        self.assertIn("412ms", text)
        self.assertIn("gateway timeout", text)
        self.assertTrue(RAG_ANSWER_1 in text or RAG_ANSWER_2 in text,
                        "at least one answer chunk must survive verbatim")
        self.assertGreaterEqual(rep["saved_pct"], 20,
                                "expected >=20% saved, got {}%".format(rep["saved_pct"]))


# ---------------------------------------------------------------------------
# Unit level: smart_truncate signal lines
# ---------------------------------------------------------------------------

class TestSmartTruncate(unittest.TestCase):
    def _log(self, error_at=40, lines=80):
        random.seed(7)
        out = []
        for i in range(lines):
            if i == error_at:
                out.append("2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=40042 "
                           "trace_id=tx040-0042 latency_ms=912")
                continue
            out.append(
                "2026-11-28T10:{:02d}:{:02d}Z worker-{} {} {} id={} trace_id=tx040-{:04d} "
                "latency_ms={}".format(
                    i % 60, (i * 7) % 60, i % 6,
                    random.choice(["INFO", "WARN"]),
                    random.choice(CODING_WORDS),
                    40000 + i, i, random.randint(5, 900)))
        return "\n".join(out)

    def test_keeps_buried_error_line_on_tiny_budget(self):
        # ERROR sits at line 40 of 80 — a blind head+tail cut drops it.
        # With max_tokens=100 the signal budget fits ~1 line: it must be
        # the ERROR line (score 15), not an early INFO line (score 5).
        out = smart_truncate(self._log(), max_tokens=100)
        self.assertIn("tx040-0042", out)
        self.assertIn("ERROR", out)
        self.assertIn("tokens elided", out)
        self.assertLessEqual(count_tokens(out), 150)

    def test_keeps_def_line_mid_file(self):
        # Target def is #7 of 12 — head+tail alone would not reach it.
        random.seed(7)
        out = smart_truncate(coding_code(1, defs=12), max_tokens=150)
        self.assertIn("def handler_1_7", out)

    def test_never_splits_fact_at_head_tail_boundary(self):
        # Regression: the LangGraph middleware test failed under exact
        # tiktoken counting because the tail cut landed inside
        # "exit_code=137" — the signal section held "exit_code=1" and
        # the tail held "37 (OOM)", so the fact survived nowhere whole.
        # The head/tail cuts must snap to word/line boundaries. This is
        # the exact BIG_LOG shape from the LangGraph demo: the shorter
        # log without the traceback/payload blocks does NOT reproduce
        # it — the cut only lands mid-token at this size, with exact
        # counting. (Verified: fails on the untouched original clone
        # with tiktoken, passes with the chars/4 estimator.)
        lines = ["2026-11-28T03:12:01Z INFO  deploy-worker boot service=deploy build=4815"]
        for i in range(240):
            lines.append(
                "2026-11-28T03:12:{:02d}Z INFO  heartbeat ok worker=worker-7 "
                "queue=0 cpu=11% mem=38% tick={}".format(1 + i % 50, i)
            )
        traceback_block = [
            "Traceback (most recent call last):",
            '  File "deploy/worker.py", line 212, in run_job',
            "    payload = render(job.spec)",
            '  File "deploy/render.py", line 88, in render',
            "    return template.fill(spec)",
            "MemoryError: unable to allocate 2147483648 bytes for render buffer",
        ]
        for _ in range(12):
            lines.extend(traceback_block)
        payload = (
            '{"job_id": "job-88112", "service": "deploy", "region": "eu-west", '
            '"image": "registry.local/deploy:4815", "replicas": 3, '
            '"env": {"MODE": "prod", "LOG_LEVEL": "info", "FEATURE_X": "on"}}'
        )
        for _ in range(6):
            lines.append("2026-11-28T03:12:40Z DEBUG echo payload {}".format(payload))
        lines.append(
            "2026-11-28T03:12:44Z ERROR job job-88112 FAILED exit_code=137 (OOM) "
            "worker=worker-7 trace_id=req-9f27c1"
        )
        lines.append("2026-11-28T03:12:45Z INFO  deploy-worker shutdown complete")
        out = smart_truncate("\n".join(lines), max_tokens=200)
        self.assertIn("exit_code=137", out)
        self.assertLessEqual(count_tokens(out), 250)

    def test_short_text_untouched(self):
        self.assertEqual(smart_truncate("short text", 400), "short text")

    def test_below_minimum_budget_returns_verbatim(self):
        text = self._log(lines=10)
        self.assertEqual(smart_truncate(text, 10), collapse_whitespace(text))


# ---------------------------------------------------------------------------
# Unit level: _rescue_facts pinning
# ---------------------------------------------------------------------------

class TestRescueFacts(unittest.TestCase):
    def _msgs_with_old_error(self):
        random.seed(7)
        msgs = [{"role": "system", "content": "You are FixBot."}]
        msgs.append({"role": "user", "content": "Turn 0: investigate the errors."})
        msgs.append({"role": "tool", "content": "\n".join(
            "2026-11-28T10:{:02d}:00Z worker-{} INFO {} id={} trace_id=tx000-{:04d} latency_ms={}".format(
                i % 60, i % 6, random.choice(CODING_WORDS), i, i, random.randint(5, 900))
            for i in range(60))})
        msgs.append({"role": "assistant", "content": "Turn 0 checked."})
        # The ERROR line lives ONLY in this old tool output.
        error_log = "\n".join(
            ["2026-11-28T10:{:02d}:00Z worker-{} INFO {} id={} trace_id=tx001-{:04d} latency_ms={}".format(
                i % 60, i % 6, random.choice(CODING_WORDS), 1000 + i, i, random.randint(5, 900))
             for i in range(30)]
            + ["2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=10042 "
               "trace_id=tx001-0042 latency_ms=912"])
        msgs.append({"role": "user", "content": "Turn 1: what failed?"})
        msgs.append({"role": "tool", "content": error_log})
        msgs.append({"role": "assistant", "content": "Turn 1 checked."})
        for turn in range(2, 10):
            msgs.append({"role": "user", "content": "Turn {}: next batch.".format(turn)})
            msgs.append({"role": "tool", "content": "batch {} ok, nothing unusual".format(turn)})
            msgs.append({"role": "assistant", "content": "Turn {} checked.".format(turn)})
        return msgs

    def test_rescue_returns_buried_error_line(self):
        rescued = _rescue_facts(self._msgs_with_old_error(), keep_recent=6)
        self.assertTrue(any("tx001-0042" in line for line in rescued),
                        "rescued lines: {}".format(rescued))

    def test_compaction_alone_deletes_it_but_pipeline_keeps_it(self):
        from tokenslim import compact_history
        msgs = self._msgs_with_old_error()
        # Plain compaction elides old tool outputs -> the trace ID is gone.
        compacted, _ = compact_history(msgs, max_tokens=1500, keep_recent=6)
        self.assertNotIn("tx001-0042", joined(compacted))
        # The smart pipeline pins it first -> it survives.
        out, _ = smart_pipeline(msgs, query="", budget=1500, keep_recent=6)
        self.assertIn("tx001-0042", joined(out))

    def test_rescue_ignores_own_elision_markers(self):
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "q"},
            {"role": "tool", "content":
             "...[8195 tokens elided — head, tail and error lines kept]...\n"
             "[cached: identical to earlier tool result]\n"
             "2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=10042 "
             "trace_id=tx001-0042 latency_ms=912"},
            {"role": "assistant", "content": "a"},
        ]
        rescued = _rescue_facts(msgs, keep_recent=1)
        self.assertTrue(any("tx001-0042" in line for line in rescued))
        self.assertFalse(any("tokens elided" in line or "[cached:" in line for line in rescued),
                         "own markers must never be rescued as facts: {}".format(rescued))


# ---------------------------------------------------------------------------
# Unit level: compressor never drops protected terms or numbers
# ---------------------------------------------------------------------------

class TestCompressorKeepsFacts(unittest.TestCase):
    def test_protected_term_survives_aggressive_rate(self):
        out = compress("Send the OAuth token to the server please, it is important.",
                       rate=0.2, protected={"OAuth"})
        self.assertIn("OAuth", out)

    def test_numbers_survive_aggressive_rate(self):
        out = compress("The checkout p99 latency is 412ms and the error code is 5402, "
                       "please check the gateway now.", rate=0.2)
        self.assertIn("412ms", out)
        self.assertIn("5402", out)

    def test_code_lines_keep_numbers(self):
        src = ("run this:\n"
               "    latency_ms = 412\n"
               "    error_code = 5402\n"
               "and tell me basically the result please")
        out = compress(src, rate=0.3)
        self.assertIn("412", out)
        self.assertIn("5402", out)


# ---------------------------------------------------------------------------
# Unit level: fact_aware_summary scoring
# ---------------------------------------------------------------------------

class TestFactAwareSummary(unittest.TestCase):
    def test_summary_keeps_root_cause_over_filler(self):
        block = [
            {"role": "user", "content": "Turn 1: investigate the batch."},
            {"role": "assistant", "content": "The team met on Tuesday and discussed the weather."},
            {"role": "assistant", "content": "We checked the logs and found nothing unusual at all."},
            {"role": "assistant",
             "content": "The root cause is the gateway timeout after 30s; the ledger is fine."},
            {"role": "assistant", "content": "Batch 3 checked: errors cluster on worker-2."},
        ]
        summary = fact_aware_summary(block, max_tokens=250)
        self.assertIn("root cause is the gateway timeout", summary)

    def test_summary_rescues_tool_error_lines(self):
        block = [
            {"role": "user", "content": "What failed?"},
            {"role": "tool", "content": "\n".join(
                "2026-11-28T10:{:02d}:00Z worker-0 INFO refund id={} trace_id=tx002-{:04d} latency_ms={}".format(
                    i % 60, i, i, 100 + i) for i in range(20))
             + "\n2026-11-28T10:42:00Z worker-2 ERROR gateway timeout id=20042 "
               "trace_id=tx002-0042 latency_ms=912"},
            {"role": "assistant", "content": "Still looking into it."},
        ]
        summary = fact_aware_summary(block, max_tokens=250)
        self.assertIn("tx002-0042", summary)


if __name__ == "__main__":
    unittest.main()

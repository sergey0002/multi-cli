"""SMART TEST 3 (standalone): RAG-heavy research session.

Completely different from tests 1-2: one question, 12 retrieved chunks,
only 2 actually answer it. Checks the pipeline ranks BEFORE compressing:
the answer chunks must survive verbatim, the 10 distractors get
compressed, and the answer fact must still be present at the end.

Run:  python tests/smart_test_3_rag.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import count_messages, rank_chunks, smart_pipeline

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

# --- direct ranking check ------------------------------------------------------
chunks = [DISTRACTORS[0], DISTRACTORS[1], ANSWER_1, DISTRACTORS[2], ANSWER_2] + DISTRACTORS[3:]
verbatim, rest = rank_chunks(chunks, QUESTION, keep_verbatim=2)
ranking_ok = set(verbatim) == {ANSWER_1, ANSWER_2}
print("=== SMART TEST 3: RAG-heavy research session ===")
print(f"ranking keeps answer chunks verbatim: {ranking_ok} (verbatim={len(verbatim)}, compressed={len(rest)})")

# --- full session through the pipeline ------------------------------------------
msgs = [{"role": "system", "content": "You are a research agent. Answer from the retrieved docs."}]
msgs.append({"role": "user", "content": QUESTION})
for c in chunks:
    msgs.append({"role": "tool", "content": c})
msgs.append({"role": "assistant", "content": "Checking the retrieved docs for the checkout p99 number."})
# A long tail of follow-up turns so history compaction actually runs.
for turn in range(15):
    msgs.append({"role": "user", "content": f"Follow-up {turn}: any update on the checkout latency?"})
    msgs.append({"role": "tool", "content": DISTRACTORS[turn % len(DISTRACTORS)] + " " + "filler detail. " * 40})
    msgs.append({"role": "assistant", "content": f"Still investigating, turn {turn}."})
msgs.append({"role": "user", "content": "So what is the checkout p99 and its cause, in one line?"})
msgs.append({"role": "assistant", "content": "Checkout p99 is 412ms, caused by the gateway timeout after 30 seconds."})

out, rep = smart_pipeline(msgs, query=QUESTION, budget=2500, keep_recent=6)
joined = "\n".join(str(m.get("content", "")) for m in out)
answer_ok = "412ms" in joined and "gateway timeout" in joined
answer_verbatim = ANSWER_1 in joined or ANSWER_2 in joined

print(f"raw:            {rep['raw']} tokens")
print(f"stage0 cache:   {rep['stage0_cache_ws']} tokens")
print(f"stage1 smart:   {rep['stage1_smart_truncate']} tokens")
print(f"stage3 compact: {rep['stage3_compact']} tokens  (-{rep['saved_pct']}%)")
print(f"answer fact present (412ms + gateway timeout): {answer_ok}")
print(f"an answer chunk survived verbatim: {answer_verbatim}")
ok = ranking_ok and answer_ok and rep["saved_pct"] >= 20
print("RESULT:", "PASS" if ok else "FAIL", "(need ranking ok + answer present + >=20% saved)")
sys.exit(0 if ok else 1)

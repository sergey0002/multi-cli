# Headroom's own benchmark inputs vs TokenSlim

Date: 2026-11-28. Headroom's published proof table, reproduced with its own
seeded generators, then TokenSlim's `smart_pipeline` run on the exact same
message lists. No number here is invented; every count was measured in the
runs below.

## Versions and commands

- Headroom repo: cloned to `~/workspace/headroom-repo`, commit
  `6a50f22cb38df8a57ff628db6540a54932bb786e` (2026-11-26, `v0.45.0-45-g6a50f22c`).
- Headroom package used: `headroom-ai 0.45.0` (installed in
  `~/workspace/headroom-test-venv`). `uv` is not installed on this machine,
  so the published `uv run python benchmarks/index_proof_table.py` was run as
  the venv python on the same file. The scenario generators came from the
  repo HEAD above; `compress()` came from installed 0.45.0.
- TokenSlim: `~/workspace/tokenslim/tokenslim`, `smart_pipeline` with
  `budget=2500, keep_recent=6, query=""`.
- Shared counter for both tools: tiktoken `cl100k_base` via
  `tokenslim.count_messages` (full message list, all roles).
- `HEADROOM_OFFLINE=1` was set for all Headroom runs (zero-network).

Commands:

```bash
cd ~/workspace/headroom-repo
HEADROOM_OFFLINE=1 ~/workspace/headroom-test-venv/bin/python \
    benchmarks/index_proof_table.py --seed 20260902
# raw output: tests/headroom_proof_rerun.log

~/workspace/headroom-test-venv/bin/python tests/benchmark_headroom_own.py
# script: tests/benchmark_headroom_own.py ; this file is its report
```

## Proof-table reproduction verdict: REPRODUCES EXACTLY

All four scenarios and the total match the numbers published in Headroom's
README, token for token:

| Scenario | Published before -> after | Re-run before -> after |
|---|---:|---:|
| Code search (100 results) | 17,199 -> 13,597 (21%) | 17,199 -> 13,597 (21%) |
| SRE incident debugging | 55,957 -> 24,340 (57%) | 55,957 -> 24,340 (57%) |
| Codebase exploration | 58,801 -> 33,895 (42%) | 58,801 -> 33,895 (42%) |
| GitHub issue triage | 46,067 -> 32,429 (30%) | 46,067 -> 32,429 (30%) |
| TOTAL | 178,024 -> 104,261 (41%) | 178,024 -> 104,261 (41%) |

The re-run used the proof table's own method (gpt-5.6 `TiktokenCounter`,
tool messages only). The script also re-checks these counts internally and
prints `PROOF TABLE REPRODUCES EXACTLY: True`.

## Head-to-head on the same inputs

Raw = full message list counted with the shared cl100k counter. "Headroom
(own)" is the proof-table method above. "Headroom (shared)" and "TokenSlim"
are both counted with the shared counter, so those two columns are directly
comparable. Facts: 3-5 load-bearing facts per scenario, extracted from the
generated input itself and asserted present in the input before checking
either tool's output (exact-substring match).

| Scenario | Raw (shared) | Headroom own | Headroom shared | TokenSlim shared | Facts Headroom | Facts TokenSlim |
|---|---:|---:|---:|---:|---:|---:|
| Code search (100 results) | 16,909 | 17,199 -> 13,597 (-20.9%) | 16,909 -> 13,389 (-20.8%) | 16,909 -> 316 (-98.1%) | 4/4 | 1/4 |
| SRE incident debugging | 55,909 | 55,957 -> 24,340 (-56.5%) | 55,909 -> 24,276 (-56.6%) | 55,909 -> 913 (-98.4%) | 4/5 | 1/5 |
| Codebase exploration | 58,278 | 58,801 -> 33,895 (-42.4%) | 58,278 -> 33,175 (-43.1%) | 58,278 -> 884 (-98.5%) | 4/4 | 2/4 |
| GitHub issue triage | 46,051 | 46,067 -> 32,429 (-29.6%) | 46,051 -> 32,481 (-29.5%) | 46,051 -> 925 (-98.0%) | 5/5 | 2/5 |
| **TOTAL** | **177,147** | **178,024 -> 104,261 (-41.4%)** | **177,147 -> 103,321 (-41.7%)** | **177,147 -> 3,038 (-98.3%)** | **17/18** | **6/18** |

(Own-count "before" and shared-count "raw" differ slightly because the
proof table counts tool messages only with the gpt-5.6 tokenizer, while the
shared counter counts the full list with cl100k.)

### Which facts were kept / missed

- Code search (4 facts: sha of items 0/50/99, repo of item 0):
  Headroom 4/4. TokenSlim kept only the repo name; all three shas missed.
- SRE (5 facts: trace_id of first/middle/last ERROR log entries, DB row
  email `user10150@example.com`, fs path `src/services/payment_processor.py`):
  Headroom 4/5 — missed only the fs path. TokenSlim 1/5 — kept only the
  first ERROR trace_id; middle and last ERROR trace_ids, the DB email and
  the fs path all missed.
- Codebase exploration (4 facts: middle filesystem-tree file path, fs path
  `src/auth/jwt_handler.py`, code-search sha of item 0, match line
  `def process_authentication(self, data):`): Headroom 4/4. TokenSlim 2/4 —
  kept the jwt_handler path and the def line; missed the tree path and the sha.
- Issue triage (5 facts: issue titles #1000/#1050/#1099, code-search sha of
  item 0, trace_id of first ERROR log entry): Headroom 5/5. TokenSlim 2/5 —
  kept issue #1000's title and the first ERROR trace_id; missed #1050, #1099
  and the sha.

Pattern, stated plainly: TokenSlim's ~98% here comes from truncating each
single-line JSON tool dump to ~400 tokens (head + tail + a few high-signal
lines). Content at the start of a payload and ERROR-level lines near the
start survive; unique identifiers in the middle of a payload do not.
Headroom keeps the payload structure and 17/18 facts at 21-57% savings.

## Accuracy evals (`python -m headroom.evals suite --tier 1`): COULD NOT RUN HERE

Attempted twice (with and without `HEADROOM_OFFLINE=1`). Exact failures:

- `Proxy failed to start within 30 seconds` — the suite starts the Headroom
  proxy (`python -m headroom.proxy.server --port 8787`) for the lm-eval
  benchmarks. Direct run of that module fails immediately with
  `ModuleNotFoundError: No module named 'fastapi'` (the venv's headroom
  0.45.0 install has no fastapi). Without a proxy, GSM8K, TruthfulQA and
  MMLU are SKIPPED ("WARNING: Headroom proxy not available. Skipping
  lm-eval benchmarks").
- `Benchmark SQuAD v2 failed: HuggingFace datasets required for this
  loader. Install with: pip install headroom-ai[evals]` (the `datasets`
  package is not installed here).
- `Benchmark BFCL failed: Missing credentials. ... set the OPENAI_API_KEY
  or OPENAI_ADMIN_KEY environment variable.` Same for "Tool Outputs".
  No OpenAI key exists on this machine.
- `Benchmark CCR Round-trip failed: No module named 'headroom._core'`
  (the Rust extension is absent from this install).

So no eval score (GSM8K / TruthfulQA / SQuAD v2 / BFCL) was measured here.
Running the suite needs: `headroom-ai[evals]` (datasets + fastapi), a
running proxy, and an `OPENAI_API_KEY` with network model access.

### Audit-finding check (akillness.github.io: 0 tokens saved on GSM8K prompts)

Checked against the code and reproduced locally. The proxy's
`CompressionDecision.decide` (`headroom/proxy/compression_decision.py`)
only gates on bypass header / `config.optimize` / empty messages /
license — it does NOT skip short prompts. But `compress()` itself returns
short prose user messages unchanged: run locally, two GSM8K-style prompts
gave `before=34 after=34 saved=0` and `before=39 after=39 saved=0`, with
transform `router:protected:user_message`. The default config protects user
messages, and a single-message math prompt contains no compressible
structure. The audit finding is consistent with what the code does: the
prompt is not "skipped" by a passthrough decision, it is passed through the
pipeline and the pipeline finds nothing to cut. Headroom's own README says
the same thing in other words ("little on prose").

## Limitations (read before quoting any number)

- These four scenarios are synthetic generators (seeded random JSON: fake
  repos, fake log lines, fake DB rows), not real agent traffic. They measure
  what each tool does to repetitive structured JSON, which is Headroom's
  home turf by design and TokenSlim's weakest shape (single-line dumps).
- TokenSlim's -98% on these inputs is mostly deletion: each tool dump is
  cut to ~400 tokens. The fact-recall column (6/18) is the price, shown
  above. TokenSlim's -98% numbers on its own fixtures
  (`tests/smart_test_1_coding.py`, `tests/smart_test_2_persian.py`) come
  from a different mechanism — history compaction deleting old turns — with
  load-bearing facts pinned into a rescue note, and those fixtures check
  5/5 facts kept. Same headline percentage, different mechanism, different
  fact cost; do not quote one as if it were the other.
- Headroom's proof table counts tool messages only, with the gpt-5.6
  tokenizer; the shared cl100k counts in the table above count the full
  message list. Both are shown so neither tool is judged on the other's
  ruler.
- Headroom was run as installed 0.45.0, not built from the repo HEAD
  (45 commits newer); the generators were the repo HEAD's. The proof table
  still reproduced exactly, so this did not change the outcome here.
- The accuracy evals were not run (see above). No accuracy claim for either
  tool is made in this file.

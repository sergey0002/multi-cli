# Changelog

All notable changes to this project will be documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/) and the project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `smart.smart_pipeline()` — layered pipeline: whitespace/cache dedupe, signal-aware truncation (head + tail + ERROR lines), global RAG ranking, fact-aware history compaction with a pinned rescue note for key facts from old tool outputs.
- `tests/test_fact_recall.py` — 18 regression tests proving compressed output keeps load-bearing facts (trace IDs, ERROR lines, amounts, answers) in English; run by `unittest discover`.
- `tests/benchmark_headroom.py` — head-to-head vs Headroom 0.45.0 on identical inputs, same tiktoken counter.
- CI `smart-tests` job running the 2 standalone smart-test scripts.

### Fixed
- `smart_truncate` dropped facts living in a single over-long line (e.g. one-line JSON): it now keeps the window around the signal match instead of the whole line.

## [1.0.0] - 2026-12-01

### Added
- Monorepo merge: `tokenslim-mcp`, `tokenslim-gateway` and
  `tokenslim-langgraph` (previously separate repos) now live in this
  repo as `mcp/`, `gateway/` and `langgraph/`, with no code changes —
  relocation only. One root README, one CHANGELOG, one CI workflow,
  one test command (`./run_tests.sh`).
- Unified benchmark tables in the root README with a reproduction
  command for every row.

### Fixed
- Stale head-to-head number: fixture-1 TokenSlim result was listed
  as 2,965 tokens (−98.3%); the current code measures 3,683
  (−97.9%), re-run 2026-12-01. Corrected to the measured value.
- Accuracy-eval average rounded wrong: −73.9% → −73.8% (386.4 vs
  1,475.5 average context tokens, re-derived from the saved
  results JSON).
- `smart_truncate` split a fact across the head/tail elision boundary
  when the cut landed mid-token (LangGraph middleware test failed
  under exact tiktoken counting: `exit_code=137` came out as
  `exit_code=1` … `37 (OOM)`). Head/tail cuts now snap to the nearest
  newline or space (`_snap_head_tail`, bounded to 200 chars); LangGraph
  tests are 13/13 under both counters, verified 2026-12-01.

### Known gaps (not fixed in 1.0)
- `tests/benchmark_headroom_own*.py` cannot run from a clean
  checkout: they import a `real_world_agent_benchmark` fixture
  module that was never committed. The recorded 55/55-fact table
  is labelled "recorded, not reproduced" in the README until the
  fixture is committed.

## [0.1.0] - 2026-11-28

### Added
- `compressor.compress()` — LLMLingua-style heuristic prompt compression: filler phrases, stopwords, redundancy cuts; protects code-looking lines (≥2 code signals), numbers and user-marked terms.
- `truncator` — `truncate_text` (head+tail with elision marker), `truncate_lines`, `truncate_json`, `dump_compact` (compact separators + recursive trimming).
- `compactor` — `elide_old_tool_results` and `compact_history` (MemGPT-style): stubs for old tool results, pluggable summarizer, no-progress guard and last-resort per-message trim so the budget is always met and the loop always terminates.
- `cache.TokenCache` — exact + fuzzy (word-3-gram Jaccard) response cache, FIFO eviction, saved-token tracking.
- `budget` — `allocate` (split window across sections), `select` (score-per-token greedy), `fit_text`.
- `audit` — per-role token profile, largest messages, whitespace waste, duplicate tool outputs, actionable suggestions.
- `counter` — tiktoken counting with automatic chars/4 fallback and `TOKENSLIM_NO_TIKTOKEN=1` offline override.
- CLI: `tokenslim stats | compress | trim | audit`.
- Tests: 42 unit tests, 12 stress tests, 112 adversarial cases (106 PASS / 0 FAIL / 6 by-design OBSERVE), realistic ablation benchmark (−72.5% exact tiktoken).
- Verified head-to-head vs Headroom 0.45.0 (same inputs, same tiktoken counter): 55/55 facts kept at −97.9% vs Headroom 52/55 at −41.7% (`tests/benchmark_headroom_own_extended.py`); 24-question accuracy eval matches raw context and Headroom at 23/24 with −73.9% average context tokens (`tests/accuracy_eval.py --rescore`).
- GitHub Actions CI: unit matrix (3.9–3.12), exact-tiktoken job, stress job.

### Fixed
- Code detection false positives: `[brackets]` prefixes and prose mentioning calls (e.g. "the validate() method") are compressed as text, not preserved as code.
- `TokenCache.get` fuzzy path returned the wrong lookup key (KeyError on hits).
- `compact_history` infinite loop when the recent tail alone exceeded the budget.
- Compaction can no longer inflate the context: the summarize step is only accepted when it actually shrinks, and tiny tool outputs are left verbatim instead of being replaced by a larger elision stub (both found by the fuzz suite in `tests/test_strong.py`).

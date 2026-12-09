# Build report — TokenSlim MCP v0.1.0

Built 2026-11-28, local only. Nothing was published, pushed, or signed
up for. Pattern follows Kamal's Fin MCP server (`fin-mcp`): pure tool
functions returning JSON strings, a thin FastMCP registration layer,
read-only tool annotations, closed input schemas, pytest suite with a
real stdio protocol test.

## What was built

| File | Purpose |
|---|---|
| `tokenslim_mcp/server.py` | The server: 4 tool functions + FastMCP registration + `main()` |
| `tokenslim_mcp/__init__.py` | Package docstring, `__version__ = "0.1.0"` |
| `tokenslim_mcp/__main__.py` | `python -m tokenslim_mcp` runs the server |
| `pyproject.toml` | Package `tokenslim-mcp` 0.1.0; deps `mcp<2` + `tokenslim-py>=0.1.0`; console script `tokenslim-mcp` |
| `tests/test_tokenslim_mcp.py` | 10 tests (direct tool calls + MCP protocol over stdio) |
| `README.md` | Tool table, install, Claude Code / Cursor / uvx configs, honest-numbers + honest-limits sections |
| `server.json` | MCP registry metadata, name `io.github.kamalmosadegh/tokenslim-mcp` (mirrors fin-mcp's format) |
| `GLAMA.md` | Glama-readiness note (fin-mcp has no glama.json; Glama indexes from the repo + server.json) |
| `LICENSE` | MIT, (c) 2026 Kamal Mosadegh |
| `.gitignore` | venv / caches / secrets hygiene |

## Tools

- `tokenslim_audit(messages_json, tools_json="")` — TokenSlim `audit()` +
  `suggestions()`; `largest_messages` tuples converted to JSON objects.
- `tokenslim_compress(text, rate=0.7, protected=[])` — `compress()` plus
  a per-term `protected_terms_kept` verification map.
- `tokenslim_trim(text, max_tokens=400, query="")` — `smart_truncate()`
  (not the blind `truncate_text`): head + tail + signal lines, so ERROR
  lines survive; result includes ERROR-line counts before vs after.
- `tokenslim_compact(messages_json, max_tokens=4000, keep_recent=6)` —
  `compact_history()`; result includes the library's `reported_saved`
  alongside the independently recomputed before/after counts, plus a
  `within_budget` flag.

Every tool returns `tokens_before / tokens_after / tokens_saved /
saved_pct` measured with TokenSlim's own counter, and every tool
returns `{"ok": false, "error": ...}` instead of raising on bad input.

## Test results (exact)

Environment: fresh venv, Python 3.12 — `tokenslim` 0.1.0 installed
editable from the local library source, `mcp` 1.30.0, `pytest` 9.2.0,
this package installed editable with `--no-deps` (see decisions).

```
10 passed in 2.00s
```

Coverage: tool list over a real stdio MCP session (exactly the 4
tools, read-only annotations), live `tokenslim_trim` call through the
protocol, audit counts equal to `count_messages()` on the fixture,
compress reduces tokens while keeping the protected term `OAuth` and
the amount `4250`, compress determinism (two calls byte-identical),
trim keeps the buried `ERROR payment failed … trace_id=tx-9911` line
within budget, compact fits an 800-token budget with `saved > 0` and
the recent tail verbatim, and the three error paths (bad JSON, bad
rate, negative budget).

Spot-checked live numbers (chars/4 estimator; tiktoken not installed
in the test venv):

- trim, 402-line log, budget 200: **3,297 → 196 tokens (−94.1%)**,
  ERROR lines 1 → 1.
- compact, 37-message fat history, budget 800: **2,464 → 645 tokens**,
  within budget.
- audit on the same history: total 2,464 tokens, suggestions returned.

## Design decisions the publisher should know

1. **Dependency name.** `pyproject.toml` declares `tokenslim-py>=0.1.0`
   (the planned PyPI distribution for the library; plain `tokenslim`
   on PyPI is an unrelated project). The import name is `tokenslim`
   either way. Locally, the library was installed from source
   (`pip install -e` of the tokenslim repo), whose distribution name is
   still `tokenslim`, so this package was installed with `--no-deps`
   for the test run. When `tokenslim-py` exists on PyPI, a plain
   `pip install tokenslim-mcp` resolves everything.
2. **Trim uses `smart_truncate`, not `truncate_text`.** The task's
   requirement "keeping ERROR lines" is exactly what `smart_truncate`
   was built for; the blind head+tail truncator can cut a buried ERROR
   line. Default budget 400 matches the library default.
3. **Message inputs are JSON strings** (`messages_json`), mirroring
   fin-mcp's `links_json` / `digest_json` convention — keeps schemas
   simple and closed across MCP clients.
4. **`openWorldHint=False`** (fin-mcp uses True): these tools make no
   network calls and touch nothing outside the arguments, so the
   honest hint is False. All tools are read-only + idempotent.
5. **Future repo URL** in `server.json`, `pyproject.toml` and the
   README is `https://github.com/kamalmosadegh/tokenslim-mcp` — the
   planned home; it does not exist yet. `server.json`'s package entry
   likewise assumes a future PyPI release of `tokenslim-mcp`.
6. **No TokenCache tool.** The library's cache is stateful; MCP tools
   here are stateless per call, so caching is documented as a limit in
   the README rather than faked. A stateful cache tool is the natural
   v0.2 addition.
7. **Counting caveat for listings:** with tiktoken installed, counts
   are exact (cl100k_base); without it, the chars/4 estimator is used.
   Either way before/after use the same counter, so `saved_pct` is
   comparable. The README states this plainly.

## Not done (by design)

No git init/commit, no push, no PyPI upload, no registry or Glama
submission — publishing is a separate step for the owner.

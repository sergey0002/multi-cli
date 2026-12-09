# Integration notes

## How it works

`trim_messages()` converts the state's LangChain messages to TokenSlim
dicts (`{"role", "content"}`), runs `smart_pipeline`, and writes the
trimmed contents back onto copies of the original `ToolMessage` objects.
Identity fields never enter the dict round-trip — they live on the
message objects, which are copied with `model_copy`, so `id`,
`tool_call_id`, `name`, `status` and metadata cannot drift.

The pipeline is invoked with `keep_recent >= len(messages)` and an
effectively unbounded `budget`. In that configuration TokenSlim's
stage 3 (history compaction / summarisation) never engages, and the
rescued-facts system note is never inserted: the output list has the
same length and order as the input, guaranteed. What remains is exactly
what a state node may safely do:

- **stage 0** — whitespace collapse and exact-duplicate tool-output
  dedupe (a repeated identical dump becomes a short cache marker);
- **stage 1** — per-tool-message signal-aware truncation to
  `tool_max_tokens` (head + tail + error/signal lines; JSON payloads are
  trimmed structurally, keeping identifying keys).

As a defensive measure, if a future TokenSlim version ever returns a
different number of messages despite this configuration, the integration
falls back to trimming each tool message individually and flags
`structure_fallback` in the report.

## Choosing where to trim

- **Middleware** (`TokenSlimMiddleware`) trims at the source: the
  original fat result never lands in state, checkpoints stay small, and
  every later model call benefits. Prefer this with `create_agent`.
- **Node** (`trim_tool_messages`) trims what is already in state: the
  right tool for hand-built `StateGraph`s, for trimming results produced
  by nodes you do not control, or for re-trimming restored checkpoints.
- They compose: middleware for new results, a node pass before an
  expensive model call for inherited state.

## When NOT to use it

- **Prose-heavy contexts.** If your tool results are documents the model
  must read in full — contracts, articles, source files under review —
  trimming trades content for tokens at a bad rate (the pipeline's
  savings on unique prose are modest, and the risk is real). Retrieve
  less, or summarise deliberately, instead.
- **The output IS the deliverable.** If the agent's job is to return the
  tool output verbatim (export, copy, transform), an excerpt with
  elision markers corrupts it. Trim a *copy* for the model's context and
  keep the original in state outside `messages` if you need both.
- **Non-text results.** Image/file content blocks are passed through
  untouched by design; this package will not help there.
- **Tiny outputs.** Below the cap nothing changes — the node is a no-op,
  which is safe but also pointless to wire in.
- **Compliance / audit trails.** The trimmed message *replaces* the
  original in state. If you must retain exact tool outputs for audit,
  archive them (e.g. via the store or a side channel in your tool)
  before trimming.

## Observability

`trim_messages()` returns TokenSlim's stage report (`raw`,
`stage0_cache_ws`, `stage1_smart_truncate`, `stage3_compact`,
`saved_pct`) plus `messages_trimmed`. The node can forward it into your
state if your schema declares the key:

```python
graph.add_node("trim", make_trim_tool_messages_node(report_key="tokenslim_report"))
```

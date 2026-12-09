# Limitations (v0.1.0)

What the gateway does *not* do yet, and why. Everything here is a
deliberate scope cut for v0.1, not an oversight.

## Trimming scope

- **Text content blocks only.** Image, audio and embedded-resource
  blocks pass through byte-identical, as does a result's
  `structuredContent`. A server whose payload lives in structured
  content gains nothing from the gateway today.
- **No history compaction.** A proxy sees one result at a time, so the
  cross-message stages of TokenSlim (duplicate-output caching across a
  conversation, fact-aware history summarisation) cannot run here. If
  an upstream returns the same huge result ten times, the gateway trims
  it ten times; replacing repeats with a cache note is the in-process
  integrations' job (see tokenslim / tokenslim-langgraph).
- **Trimming is lossy by design — on redundancy.** Duplicate lines are
  dropped and, beyond the cap, so are the lowest-signal lines. Signal
  means ERROR lines, identifiers, numbers, code definitions — the facts
  the TokenSlim benchmark method tracks, and the demo/tests verify they
  survive. But a fact buried in low-signal prose can be lost. Do not
  put the gateway in front of a server whose output is unique prose
  you need verbatim (legal text, exact quotations, generated prose
  that *is* the deliverable).
- **`isError` results are never trimmed**, on purpose: an error is the
  one payload whose every line may matter for self-correction.
- **Very small caps are approximate.** TokenSlim's `smart_truncate`
  returns text unchanged under a 16-token cap, and near it the elision
  marker plus minimum head/tail fragments can overshoot the cap (a
  20-token description cap yields ~36 tokens). Practical caps are
  100+ tokens; the default is 400.

## Protocol scope

- **stdio on both sides only.** The upstream must be a command the
  gateway can spawn; HTTP/SSE upstreams are not supported yet.
- **One upstream per gateway process**, and (like any stdio server)
  one downstream connection per process. Run one gateway per server
  you want trimmed — which matches how client configs are written
  anyway.
- **Capabilities are mirrored, not invented.** Handlers are registered
  only for what the upstream's `initialize` result advertised, and the
  upstream's experimental/extension capabilities are not forwarded.
- **Sampling and elicitation are not forwarded.** If the upstream
  initiates `sampling/createMessage`, `elicitation/create` or
  `roots/list`, the gateway's client session answers with the SDK
  defaults ("Sampling not supported", etc.), so servers that *require*
  those callbacks will not work behind the gateway yet. Note the
  distinction: input-required round-trips attached to `tools/call`,
  `prompts/get` and `resources/read` **are** passed through
  (`input_responses` / `request_state` are forwarded both ways).
- **Progress** is forwarded for `tools/call` when the client attaches
  a progress token. Other request `_meta` keys are not forwarded in
  v0.1.
- **Resource subscriptions** (`resources/subscribe` / `unsubscribe`)
  are not proxied. Upstream notifications — including
  `resources/updated` — are forwarded whenever the upstream emits
  them, subscription or not.
- **Identity.** The gateway introduces itself to the upstream as
  client `tokenslim-gateway`, and to the client as server
  `tokenslim-gateway` (with the upstream's `instructions` forwarded).
  Logs on either side will show the gateway's name, not the end
  client's or the upstream's.

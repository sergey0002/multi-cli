"""Per-result trimming for the gateway.

Which TokenSlim function trims a single tool result, and why
------------------------------------------------------------
The gateway sees exactly ONE tool result at a time — there is no
conversation history to compact and no earlier tool output to dedupe
against. That rules out ``tokenslim.smart_pipeline``: its stages 0 and 3
are cross-message operations (a duplicate-output cache and fact-aware
history compaction), and its per-message stage is exactly the function
used here.

``tokenslim.smart_truncate`` is the pipeline's stage 1, designed for a
single text blob:

* whitespace is collapsed and exact-duplicate lines dropped first
  (lossless on log-style output, where most of the waste lives);
* the budget is then split head / tail / highest-signal lines, where
  "signal" means ERROR lines, identifiers, numbers, code definitions —
  the facts an agent actually needs back;
* a single-line JSON dump is trimmed *structurally* instead of by
  characters, so identifiers in the middle of the payload survive.

So the gateway calls ``smart_truncate(text, max_tokens=cap)`` directly,
with one addition of its own: text already under the cap is returned
byte-identical (``smart_truncate`` would still collapse its whitespace;
a proxy should not touch what it does not need to).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import mcp_types as types
from tokenslim import count_tokens, smart_truncate

__all__ = ["TrimStats", "trim_call_result", "trim_text"]


def trim_text(text: str, max_tokens: int) -> tuple[str, int, int]:
    """Trim one text block to ``max_tokens``; return (text, before, after).

    Text at or under the cap is returned unchanged. May raise whatever
    TokenSlim raises — callers that must not fail (the proxy path) use
    :func:`trim_call_result`, which contains failures per block.
    """
    before = count_tokens(text)
    if before <= max_tokens:
        return text, before, before
    trimmed = smart_truncate(text, max_tokens=max_tokens)
    return trimmed, before, count_tokens(trimmed)


def trim_call_result(
    result: types.CallToolResult, max_tokens: int
) -> tuple[types.CallToolResult, tuple[int, int] | None]:
    """Trim the text blocks of one tool result. NEVER raises.

    Returns ``(result, totals)`` where ``totals`` is the aggregated
    ``(tokens_before, tokens_after)`` over the blocks that changed, or
    ``None`` when nothing changed (the original object is returned).

    Rules:
    * ``is_error`` results pass through completely untouched — an error
      is the one payload whose every line may matter.
    * Only :class:`types.TextContent` blocks are trimmed. Image and
      embedded-resource blocks pass through as the identical objects.
    * ``structured_content`` is not text and is never touched.
    * Any failure inside trimming (a TokenSlim bug, a pathological
      payload) leaves that block — and if needed the whole result —
      exactly as upstream produced it. A proxy must never break the
      protocol over an optimisation.
    """
    if result.is_error:
        return result, None
    try:
        new_content: list[types.ContentBlock] = []
        total_before = 0
        total_after = 0
        changed = False
        for block in result.content:
            if not isinstance(block, types.TextContent):
                new_content.append(block)
                continue
            try:
                new_text, before, after = trim_text(block.text, max_tokens)
            except Exception:
                # One bad block must not cost the others their trim,
                # and must never cost the caller the result.
                new_content.append(block)
                continue
            if new_text == block.text:
                new_content.append(block)
                continue
            changed = True
            total_before += before
            total_after += after
            new_content.append(block.model_copy(update={"text": new_text}))
        if not changed:
            return result, None
        return result.model_copy(update={"content": new_content}), (
            total_before,
            total_after,
        )
    except Exception:
        return result, None


@dataclass
class TrimStats:
    """Session totals for --stats: one record per call that was trimmed."""

    trimmed_calls: int = 0
    tokens_before: int = 0
    tokens_after: int = 0
    per_call: list[tuple[str, int, int]] = field(default_factory=list)

    def record(self, tool_name: str, before: int, after: int) -> None:
        self.trimmed_calls += 1
        self.tokens_before += before
        self.tokens_after += after
        self.per_call.append((tool_name, before, after))

    @property
    def saved_pct(self) -> float:
        if self.tokens_before <= 0:
            return 0.0
        return 100.0 * (self.tokens_before - self.tokens_after) / self.tokens_before

    @staticmethod
    def call_line(tool_name: str, before: int, after: int) -> str:
        pct = 100.0 * (before - after) / before if before else 0.0
        return (
            f"tokenslim-gateway: {tool_name}: {before:,} -> {after:,} tokens "
            f"(-{pct:.1f}%)"
        )

    def totals_line(self) -> str:
        return (
            f"tokenslim-gateway: totals: {self.trimmed_calls} call(s) trimmed, "
            f"{self.tokens_before:,} -> {self.tokens_after:,} tokens "
            f"(-{self.saved_pct:.1f}%)"
        )

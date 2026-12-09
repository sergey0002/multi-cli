#!/usr/bin/env python3
"""MCP server for TokenSlim (stdio transport).

Tools:
  tokenslim_audit    — profile an OpenAI-style message list: where the
                       tokens go (by role, tool results, schemas), the
                       largest messages, and concrete cut suggestions.
  tokenslim_compress — LLMLingua-style prompt compression at a target
                       rate, with caller-protected terms that are never
                       dropped. No compressor model, deterministic.
  tokenslim_trim     — shrink one bulky tool output / log to a token
                       budget: head + tail + highest-signal lines, so a
                       buried ERROR line survives the cut.
  tokenslim_compact  — compact a message history to a token budget
                       (old tool results elided, old turns summarized),
                       reporting exactly how many tokens were saved.

Every tool returns the before/after token counts measured with
TokenSlim's own counter (tiktoken when available, else the chars/4
estimator), so the saving is verifiable from the result itself.

Run:  python -m tokenslim_mcp.server     (or the `tokenslim-mcp` entry point)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tokenslim
from tokenslim import (
    audit,
    compact_history,
    compress,
    count_messages,
    count_tokens,
    smart_truncate,
    suggestions,
)

TOOL_VERSION = "0.1.0"


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _saved(before: int, after: int) -> dict:
    saved = before - after
    pct = round(100.0 * saved / before, 1) if before > 0 else 0.0
    return {"tokens_before": before, "tokens_after": after,
            "tokens_saved": saved, "saved_pct": pct}


def _parse_messages(messages_json: str) -> list:
    messages = json.loads(messages_json)
    if not isinstance(messages, list):
        raise ValueError("messages_json must be a JSON array of messages")
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or "role" not in m:
            raise ValueError(
                "message {} is not an object with a 'role' field".format(i))
    return messages


def tool_tokenslim_audit(messages_json: str, tools_json: str = "") -> str:
    try:
        messages = _parse_messages(messages_json)
        tools = json.loads(tools_json) if tools_json else None
        if tools is not None and not isinstance(tools, list):
            raise ValueError("tools_json must be a JSON array of tool schemas")
        report = audit(messages, tools=tools)
        report = dict(report)
        report["largest_messages"] = [
            {"tokens": n, "index": i, "role": role}
            for (n, i, role) in report["largest_messages"]
        ]
        return _json({"ok": True, "report": report,
                      "suggestions": suggestions(report)})
    except Exception as exc:
        return _json({"ok": False, "error": str(exc)})


def tool_tokenslim_compress(text: str, rate: float = 0.7,
                            protected: list = None) -> str:
    try:
        if not (0.0 < float(rate) <= 1.0):
            raise ValueError("rate must be in (0, 1], got {}".format(rate))
        protected = list(protected or [])
        before = count_tokens(text)
        out = compress(text, rate=float(rate), protected=protected)
        after = count_tokens(out)
        kept = {term: (term.lower() in out.lower()) for term in protected}
        return _json({"ok": True, **_saved(before, after),
                      "rate": float(rate), "protected_terms_kept": kept,
                      "compressed_text": out})
    except Exception as exc:
        return _json({"ok": False, "error": str(exc)})


def tool_tokenslim_trim(text: str, max_tokens: int = 400,
                        query: str = "") -> str:
    try:
        if int(max_tokens) < 16:
            raise ValueError("max_tokens must be >= 16, got {}".format(max_tokens))
        before = count_tokens(text)
        out = smart_truncate(text, max_tokens=int(max_tokens), query=query or "")
        after = count_tokens(out)
        err = lambda s: sum(1 for line in s.splitlines() if "ERROR" in line)
        return _json({"ok": True, **_saved(before, after),
                      "max_tokens": int(max_tokens),
                      "error_lines_before": err(text),
                      "error_lines_after": err(out),
                      "trimmed_text": out})
    except Exception as exc:
        return _json({"ok": False, "error": str(exc)})


def tool_tokenslim_compact(messages_json: str, max_tokens: int = 4000,
                           keep_recent: int = 6) -> str:
    try:
        messages = _parse_messages(messages_json)
        if int(max_tokens) < 0:
            raise ValueError("max_tokens must be >= 0, got {}".format(max_tokens))
        before = count_messages(messages)
        compacted, saved = compact_history(
            messages, max_tokens=int(max_tokens),
            keep_recent=int(keep_recent))
        after = count_messages(compacted)
        return _json({"ok": True, **_saved(before, after),
                      "reported_saved": saved,
                      "max_tokens": int(max_tokens),
                      "within_budget": after <= int(max_tokens),
                      "message_count_before": len(messages),
                      "message_count_after": len(compacted),
                      "messages": compacted})
    except Exception as exc:
        return _json({"ok": False, "error": str(exc)})


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

    mcp = FastMCP("tokenslim")
    _READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                 idempotentHint=True, openWorldHint=False)

    @mcp.tool(annotations=_READ_ONLY)
    def tokenslim_audit(messages_json: str, tools_json: str = "") -> str:
        """Profile an OpenAI-style message list (messages_json = JSON array
        of {role, content} objects; tools_json = optional JSON array of
        tool schemas sent with the request). Returns where the tokens go —
        total, by role, tool-result and tool-schema share, the largest
        messages, whitespace waste, duplicate tool outputs — plus concrete
        cut suggestions, biggest win first. Measure before you cut."""
        return tool_tokenslim_audit(messages_json, tools_json)

    @mcp.tool(annotations=_READ_ONLY)
    def tokenslim_compress(text: str, rate: float = 0.7,
                           protected: list[str] = []) -> str:
        """Compress a prompt to roughly `rate` of its original token count
        (LLMLingua-style heuristics, no model, deterministic). Terms in
        `protected` (API names, IDs) are never dropped; code-looking lines
        and numbers are preserved. Returns the compressed text plus
        before/after token counts and a per-term kept check."""
        return tool_tokenslim_compress(text, rate, protected)

    @mcp.tool(annotations=_READ_ONLY)
    def tokenslim_trim(text: str, max_tokens: int = 400,
                       query: str = "") -> str:
        """Shrink one bulky tool output or log to a `max_tokens` budget:
        head + tail + the highest-signal lines, duplicates dropped first —
        so a buried ERROR line survives instead of being cut with the
        middle. With `query`, lines mentioning its words score higher.
        Returns the trimmed text, before/after token counts, and how many
        ERROR lines existed before vs after."""
        return tool_tokenslim_trim(text, max_tokens, query)

    @mcp.tool(annotations=_READ_ONLY)
    def tokenslim_compact(messages_json: str, max_tokens: int = 4000,
                          keep_recent: int = 6) -> str:
        """Compact a message history (messages_json = JSON array of
        {role, content} objects) to fit a `max_tokens` budget: old tool
        results outside the recent tail are elided, then the oldest
        non-system turns are summarized. The last `keep_recent` non-system
        messages stay verbatim. Returns the compacted messages plus
        before/after counts, tokens saved, and whether the result is
        within budget."""
        return tool_tokenslim_compact(messages_json, max_tokens, keep_recent)

    # Advertise closed schemas so clients stop sending (and stop
    # typo-ing) unknown arguments — same hardening as fin-mcp.
    try:
        for _tool in mcp._tool_manager.list_tools():
            _tool.parameters["additionalProperties"] = False
    except Exception:
        pass

    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Tests for the TokenSlim MCP server.

Two layers:
- direct calls of the tool functions in tokenslim_mcp.server (the same
  functions the MCP registration wraps), asserting on the JSON results;
- one real MCP protocol test over stdio: initialize, list_tools, and a
  live tool call through a ClientSession.

Token counts come from TokenSlim's own counter, so the numbers the
tests assert on are the same numbers the tools report.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tokenslim import count_messages, count_tokens  # noqa: E402
from tokenslim_mcp.server import (  # noqa: E402
    tool_tokenslim_audit,
    tool_tokenslim_compact,
    tool_tokenslim_compress,
    tool_tokenslim_trim,
)

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TOOLS = ["tokenslim_audit", "tokenslim_compact",
                  "tokenslim_compress", "tokenslim_trim"]


def parse(result: str) -> dict:
    return json.loads(result)


# ---------------------------------------------------------------- fixtures

def fat_history(n_turns=12, tool_chars=700):
    msgs = [{"role": "system", "content": "You are a coding agent."}]
    for i in range(n_turns):
        msgs.append({"role": "user",
                     "content": "Step {}: run the test suite and check.".format(i)})
        msgs.append({"role": "tool",
                     "content": ("log line {} ".format(i) * (tool_chars // 11))})
        msgs.append({"role": "assistant",
                     "content": "Step {} done, moving on.".format(i)})
    return msgs


def log_with_buried_error(n_lines=400):
    lines = ["INFO boot sequence start"]
    for i in range(n_lines):
        lines.append("INFO worker heartbeat ok seq={}".format(i))
    lines.insert(n_lines // 2,
                 "ERROR payment failed trace_id=tx-9911 amount=4250")
    lines.append("INFO shutdown complete")
    return "\n".join(lines)


FILLER_PROMPT = (
    "Please note that, basically, in order to configure the OAuth flow, "
    "it is important to note that you should basically check the settings "
    "and the configuration and the options very carefully, and essentially "
    "the invoice total was 4250 dollars and the payment is actually due, "
    "and as a matter of fact the team should really review the report and "
    "the summary and the details again and again in order to be sure that "
    "all of the values and all of the numbers are correct and complete."
)


# ------------------------------------------------------------------- audit

def test_audit_returns_counts_and_suggestions():
    msgs = fat_history(n_turns=4)
    out = parse(tool_tokenslim_audit(json.dumps(msgs)))
    assert out["ok"] is True
    report = out["report"]
    assert report["total_tokens"] == count_messages(msgs)
    assert report["total_tokens"] > 0
    assert report["by_role"]["tool"] > report["by_role"]["user"]
    assert report["message_count"] == len(msgs)
    assert report["largest_messages"][0]["role"] == "tool"
    assert isinstance(out["suggestions"], list) and out["suggestions"]


def test_audit_rejects_bad_input():
    out = parse(tool_tokenslim_audit("not json"))
    assert out["ok"] is False and "error" in out
    out = parse(tool_tokenslim_audit(json.dumps([{"content": "no role"}])))
    assert out["ok"] is False


# ---------------------------------------------------------------- compress

def test_compress_reduces_and_keeps_protected_term_and_fact():
    out = parse(tool_tokenslim_compress(
        FILLER_PROMPT, rate=0.5, protected=["OAuth"]))
    assert out["ok"] is True
    assert out["tokens_before"] == count_tokens(FILLER_PROMPT)
    assert out["tokens_after"] < out["tokens_before"]
    assert out["tokens_saved"] == out["tokens_before"] - out["tokens_after"]
    assert out["protected_terms_kept"] == {"OAuth": True}
    assert "OAuth" in out["compressed_text"]
    # the load-bearing fact (the amount) survives compression
    assert "4250" in out["compressed_text"]


def test_compress_is_deterministic():
    a = tool_tokenslim_compress(FILLER_PROMPT, rate=0.6, protected=["OAuth"])
    b = tool_tokenslim_compress(FILLER_PROMPT, rate=0.6, protected=["OAuth"])
    assert a == b


def test_compress_rejects_bad_rate():
    out = parse(tool_tokenslim_compress(FILLER_PROMPT, rate=1.5))
    assert out["ok"] is False


# -------------------------------------------------------------------- trim

def test_trim_keeps_the_buried_error_line():
    log = log_with_buried_error()
    out = parse(tool_tokenslim_trim(log, max_tokens=200))
    assert out["ok"] is True
    assert out["tokens_before"] == count_tokens(log)
    assert out["tokens_after"] < out["tokens_before"]
    assert out["tokens_after"] <= 280  # budget 200 + marker/slack
    assert out["error_lines_before"] == 1
    assert out["error_lines_after"] == 1
    assert "ERROR payment failed" in out["trimmed_text"]
    assert "tx-9911" in out["trimmed_text"]


def test_trim_short_text_is_unchanged():
    out = parse(tool_tokenslim_trim("ERROR tiny log", max_tokens=400))
    assert out["ok"] is True
    assert out["tokens_saved"] == 0
    assert out["trimmed_text"] == "ERROR tiny log"


# ----------------------------------------------------------------- compact

def test_compact_fits_budget_and_reports_savings():
    msgs = fat_history()
    out = parse(tool_tokenslim_compact(
        json.dumps(msgs), max_tokens=800, keep_recent=4))
    assert out["ok"] is True
    assert out["tokens_before"] == count_messages(msgs)
    assert out["tokens_saved"] > 0
    assert out["tokens_after"] <= 800
    assert out["within_budget"] is True
    assert out["tokens_after"] == count_messages(out["messages"])
    # the recent tail survives verbatim
    assert out["messages"][-1]["content"] == msgs[-1]["content"]


def test_compact_rejects_negative_budget():
    out = parse(tool_tokenslim_compact(json.dumps(fat_history(2)),
                                       max_tokens=-5))
    assert out["ok"] is False


# ---------------------------------------------------------------- protocol

def test_mcp_protocol_tool_list_and_live_call():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tokenslim_mcp.server"],
            cwd=str(ROOT),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout=30)
                listed = await session.list_tools()
                names = sorted(t.name for t in listed.tools)
                assert names == EXPECTED_TOOLS, names
                for t in listed.tools:
                    assert t.annotations is not None
                    assert t.annotations.readOnlyHint is True
                    assert t.annotations.destructiveHint is False
                res = await asyncio.wait_for(
                    session.call_tool(
                        "tokenslim_trim",
                        {"text": log_with_buried_error(), "max_tokens": 200}),
                    timeout=30)
                text = "".join(
                    getattr(c, "text", "") for c in res.content)
                out = json.loads(text)
                assert out["ok"] is True
                assert out["error_lines_after"] == 1
                assert out["tokens_saved"] > 0

    asyncio.run(run())

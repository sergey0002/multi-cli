"""Unit tests for the per-result trimming layer (no subprocesses)."""

import mcp_types as types
import pytest
from tokenslim import count_tokens

import fake_upstream as fu
from tokenslim_gateway import trim as trim_mod
from tokenslim_gateway.trim import TrimStats, trim_call_result, trim_text

CAP = 400


def _text_result(text: str, **kw) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], **kw
    )


def test_trim_text_under_cap_is_byte_identical():
    text = "short result\nwith trailing spaces   \n\n\nkept as-is"
    out, before, after = trim_text(text, CAP)
    assert out == text
    assert before == after == count_tokens(text)


def test_trim_text_big_log_shrinks_and_keeps_facts():
    out, before, after = trim_text(fu.BIG_LOG, CAP)
    assert after <= CAP
    assert after <= 0.2 * before  # >= 80% fewer tokens
    for fact in fu.FACTS:
        assert fact in out


def test_error_result_passes_through_untouched():
    result = _text_result(fu.BIG_LOG, is_error=True)
    out, totals = trim_call_result(result, CAP)
    assert out is result
    assert totals is None
    assert out.content[0].text == fu.BIG_LOG


def test_non_text_blocks_pass_through_identical():
    image = types.ImageContent(type="image", data="aGVsbG8=", mime_type="image/png")
    embedded = types.EmbeddedResource(
        type="resource",
        resource=types.TextResourceContents(
            uri=fu.RESOURCE_URI, text=fu.RESOURCE_TEXT, mime_type="text/plain"
        ),
    )
    result = types.CallToolResult(
        content=[
            types.TextContent(type="text", text=fu.BIG_LOG),
            image,
            embedded,
        ]
    )
    out, totals = trim_call_result(result, CAP)
    assert totals is not None
    assert out.content[1] is image
    assert out.content[2] is embedded
    assert count_tokens(out.content[0].text) <= CAP


def test_structured_content_is_never_touched():
    structured = {"rows": [{"id": i, "payload": "x" * 50} for i in range(50)]}
    result = _text_result(fu.BIG_LOG, structured_content=structured)
    out, totals = trim_call_result(result, CAP)
    assert totals is not None
    assert out.structured_content == structured


def test_small_result_unchanged():
    result = _text_result(fu.SMALL_TEXT)
    out, totals = trim_call_result(result, CAP)
    assert out is result
    assert totals is None


def test_trimming_failure_yields_original_content(monkeypatch):
    def boom(text, max_tokens):
        raise RuntimeError("trimmer exploded")

    monkeypatch.setattr(trim_mod, "smart_truncate", boom)
    result = _text_result(fu.BIG_LOG)
    out, totals = trim_call_result(result, CAP)
    assert out.content[0].text == fu.BIG_LOG
    assert totals is None


def test_stats_accounting():
    stats = TrimStats()
    stats.record("big_log", 8000, 400)
    stats.record("big_log", 2000, 100)
    assert stats.trimmed_calls == 2
    assert stats.tokens_before == 10000
    assert stats.tokens_after == 500
    assert stats.saved_pct == pytest.approx(95.0)
    assert "big_log" in TrimStats.call_line("big_log", 8000, 400)
    assert "2 call(s) trimmed" in stats.totals_line()

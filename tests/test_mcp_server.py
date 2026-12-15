"""MCP-фасад multi-cli-mcp: JSON-RPC, exec_batch/expand, бюджеты и курсоры."""
from __future__ import annotations

import io
import json

import pytest

from multi_cli import mcp_server


def _call(req_id, name, arguments):
    return mcp_server.dispatch({
        "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
        "params": {"name": name, "arguments": arguments}}, cfg={})


def _text(resp):
    return json.loads(resp["result"]["content"][0]["text"])


def test_protocol_and_dispatch_basics():
    init = mcp_server.dispatch({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2024-11-05"}})
    assert init["result"]["protocolVersion"] == "2024-11-05"
    assert init["result"]["serverInfo"]["name"] == "multi-cli"
    init2 = mcp_server.dispatch({"jsonrpc": "2.0", "id": 2, "method": "initialize",
                                 "params": {"protocolVersion": "nope"}})
    assert init2["result"]["protocolVersion"] == mcp_server.DEFAULT_PROTOCOL
    init3 = mcp_server.dispatch({"jsonrpc": "2.0", "id": 3,
                                 "method": "initialize", "params": None})
    assert init3["result"]["protocolVersion"] == mcp_server.DEFAULT_PROTOCOL
    assert mcp_server.dispatch(
        {"jsonrpc": "2.0", "id": 4, "method": "ping"})["result"] == {}
    tools = mcp_server.dispatch(
        {"jsonrpc": "2.0", "id": 5, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in tools] == ["exec_batch", "expand"]
    assert mcp_server.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    bad = mcp_server.dispatch({"jsonrpc": "2.0", "id": 6})
    assert bad["error"]["code"] == -32600
    bad_params = mcp_server.dispatch(
        {"jsonrpc": "2.0", "id": 7, "method": "ping", "params": []})
    assert bad_params["error"]["code"] == -32602
    unknown = mcp_server.dispatch(
        {"jsonrpc": "2.0", "id": 8, "method": "nope"})
    assert unknown["error"]["code"] == -32601


def test_command_specs_and_validation():
    assert mcp_server._command_specs(
        ["echo hi", {"id": "x", "cmd": "pwd"}], ["f +1 2", {"file": "g"}]) == [
        "--cmd", "id=c1 :: echo hi", "--cmd", "id=x :: pwd",
        "--read", "id=r1 :: f +1 2", "--read", "id=r2 :: g +1 100"]
    with pytest.raises(mcp_server.McpError, match="commands must be an array"):
        mcp_server._command_specs({}, [])
    with pytest.raises(mcp_server.McpError, match="reads must be an array"):
        mcp_server._command_specs([], {})
    with pytest.raises(mcp_server.McpError, match="commands or reads"):
        mcp_server._command_specs([], [])
    for commands, msg in (
        ([{"id": "a", "cmd": ""}], "cmd"),
        ([{"id": 1, "cmd": "x"}], "id"),
        ([123], "string or object"),
    ):
        with pytest.raises(mcp_server.McpError, match=msg):
            mcp_server._command_specs(commands, [])
    for reads, msg in (
        ([{"file": ""}], "file"),
        ([{"file": "f", "id": 1}], "id"),
        ([123], "string or object"),
    ):
        with pytest.raises(mcp_server.McpError, match=msg):
            mcp_server._command_specs([], reads)


def test_limits_and_paginate():
    assert mcp_server._mcp_cfg(None) == {}
    assert mcp_server._mcp_cfg({"mcp": []}) == {}
    assert mcp_server._limit({"mcp": {"max_tokens": "bad"}}, "max_tokens", 10) == 10
    assert mcp_server._limit({"mcp": {"max_tokens": 5}}, "max_tokens", 10) == 5
    rows = [{"id": f"r{i}", "body": "x" * 80} for i in range(5)]
    meta = {"total": 5}
    with pytest.raises(mcp_server.McpError, match="cursor"):
        mcp_server._paginate(rows, meta, -1, 100)
    unlimited = mcp_server._paginate(rows, meta, 0, 0)
    assert len(unlimited["rows"]) == 5 and unlimited["next_cursor"] is None
    assert unlimited["truncated"] is False
    big = mcp_server._paginate(rows, meta, 0, 100000)
    assert len(big["rows"]) == 5 and big["next_cursor"] is None
    tiny = mcp_server._paginate(rows, meta, 0, 1)
    assert len(tiny["rows"]) == 1 and tiny["next_cursor"] == 1
    assert tiny["truncated"] is True
    clamped = mcp_server._paginate(rows, meta, 99, 100)
    assert clamped["rows"] == [] and clamped["cursor"] == 5
    assert clamped["next_cursor"] is None


def test_decode_capped_branches():
    assert mcp_server._decode_capped(b"hello", 0) == ("hello", 5)
    assert mcp_server._decode_capped(b"hello", 100) == ("hello", 5)
    text, used = mcp_server._decode_capped(b"a b c d e f g h i j k l", 2)
    assert 0 < used < 12 and text
    assert mcp_server._decode_capped(b"\xffok", 0)[0] == "�ok"


def test_exec_batch_mock_rows_meta_and_errors(monkeypatch):
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        lines = [
            json.dumps({"id": "a", "status": "ok"}),
            "",
            json.dumps({"_meta": {"total": 1, "failed": 0}}),
        ]
        return 0, "\n".join(lines) + "\n", ""

    monkeypatch.setattr(mcp_server, "_run_exec", fake_run)
    resp = _call(1, "exec_batch", {
        "commands": [{"id": "a", "cmd": "echo ok"}],
        "detail": "full", "timeout": 5, "cursor": 0})
    payload = _text(resp)
    assert resp["result"]["isError"] is False
    assert payload["rows"] == [{"id": "a", "status": "ok"}]
    assert payload["meta"] == {"total": 1, "failed": 0}
    assert captured["argv"][-4:] == ["--detail", "full", "--timeout", "5"]
    # meta не объект → {}
    monkeypatch.setattr(mcp_server, "_run_exec", lambda argv: (
        1, json.dumps({"_meta": "bad"}) + "\n[1]\n", ""))
    payload2 = _text(_call(2, "exec_batch", {"commands": ["x"]}))
    assert payload2["meta"] == {} and payload2["rows"] == []
    # rc=2 → isError с текстом ошибки (stderr/stdout)
    monkeypatch.setattr(mcp_server, "_run_exec", lambda argv: (2, "out", "err"))
    assert _text(_call(3, "exec_batch", {"commands": ["x"]}))["error"].endswith("err")
    monkeypatch.setattr(mcp_server, "_run_exec", lambda argv: (2, "out", ""))
    assert "out" in _text(_call(4, "exec_batch", {"commands": ["x"]}))["error"]
    # битый JSONL
    monkeypatch.setattr(mcp_server, "_run_exec", lambda argv: (0, "{bad\n", ""))
    assert "invalid JSONL" in _text(_call(5, "exec_batch", {"commands": ["x"]}))["error"]
    # OSError из запуска
    def boom(argv):
        raise OSError("no exec")
    monkeypatch.setattr(mcp_server, "_run_exec", boom)
    assert "no exec" in _text(_call(6, "exec_batch", {"commands": ["x"]}))["error"]


def test_exec_batch_validation_and_unexpected_error(monkeypatch):
    assert "meta|preview|full" in _text(
        _call(1, "exec_batch", {"commands": ["x"], "detail": "weird"}))["error"]
    assert "cursor" in _text(
        _call(2, "exec_batch", {"commands": ["x"], "cursor": True}))["error"]
    assert "cursor" in _text(
        _call(3, "exec_batch", {"commands": ["x"], "cursor": "1"}))["error"]
    assert "commands or reads" in _text(_call(4, "exec_batch", {}))["error"]
    assert "commands or reads" in _text(_call(5, "exec_batch", None))["error"]
    with pytest.raises(mcp_server.McpError, match="commands or reads"):
        mcp_server._tool_exec_batch({}, {})
    with pytest.raises(mcp_server.McpError, match="arguments must be an object"):
        mcp_server._tool_exec_batch(None, {})
    monkeypatch.setattr(mcp_server, "_tool_exec_batch",
                        lambda args, cfg: (_ for _ in ()).throw(RuntimeError("boom")))
    assert "boom" in _text(_call(6, "exec_batch", {"commands": ["x"]}))["error"]
    resp = mcp_server.dispatch({"jsonrpc": "2.0", "id": 7,
                                "method": "tools/call",
                                "params": {"name": "nope", "arguments": {}}})
    assert resp["result"]["isError"] is True


def test_run_exec_real_error(monkeypatch):
    def boom(*a, **k):
        raise OSError("nope")
    monkeypatch.setattr(mcp_server.subprocess, "run", boom)
    with pytest.raises(mcp_server.McpError, match="failed to start"):
        mcp_server._run_exec([])


def test_expand_branches(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
    from multi_cli import store
    ident = "spill-1"
    store.spill(ident, "stdout", "hello world " * 20)
    store.spill(ident, "stderr", b"\xffok")
    with pytest.raises(mcp_server.McpError, match="arguments must be an object"):
        mcp_server._tool_expand([], {})
    with pytest.raises(mcp_server.McpError, match="id"):
        mcp_server._tool_expand({}, {})
    with pytest.raises(mcp_server.McpError, match="id"):
        mcp_server._tool_expand({"id": ""}, {})
    with pytest.raises(mcp_server.McpError, match="channel"):
        mcp_server._tool_expand({"id": ident, "channel": "weird"}, {})
    with pytest.raises(mcp_server.McpError, match="offset"):
        mcp_server._tool_expand({"id": ident, "offset": -1}, {})
    with pytest.raises(mcp_server.McpError, match="offset"):
        mcp_server._tool_expand({"id": ident, "offset": True}, {})
    with pytest.raises(mcp_server.McpError, match="not found"):
        mcp_server._tool_expand({"id": "missing"}, {})
    full = mcp_server._tool_expand({"id": ident}, {})
    assert full["text"].startswith("hello world") and full["truncated"] is False
    assert full["next_offset"] is None
    empty = mcp_server._tool_expand({"id": ident, "offset": full["total_bytes"]}, {})
    assert empty["text"] == "" and empty["bytes"] == 0 and empty["truncated"] is False
    part = mcp_server._tool_expand({"id": ident}, {"mcp": {"max_bytes": 5}})
    assert part["bytes"] == 5 and part["truncated"] is True
    assert part["next_offset"] == 5
    tok = mcp_server._tool_expand({"id": ident},
                                  {"mcp": {"max_bytes": 0, "max_tokens": 2}})
    assert tok["truncated"] is True and tok["next_offset"] < tok["total_bytes"]
    unlimited = mcp_server._tool_expand(
        {"id": ident}, {"mcp": {"max_bytes": 0, "max_tokens": 0}})
    assert unlimited["truncated"] is False
    bad = mcp_server._tool_expand({"id": ident, "channel": "stderr"}, {})
    assert "\ufffd" in bad["text"]
    assert mcp_server._tool_expand({"id": ident, "channel": "stderr"},
                                   {"mcp": {"max_tokens": 0}})["text"] == "\ufffdok"


def test_main_protocol_loop_and_real_exec(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
    lines = [
        "",
        "{bad json",
        "[1, 2]",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05"}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "exec_batch", "arguments": {
                        "commands": [{"id": "m1", "cmd": "printf ok"}],
                        "detail": "meta"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "expand", "arguments": {
                        "id": "m1", "channel": "stdout", "offset": 0}}}),
    ]
    import sys
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert mcp_server.main([]) == 0
    responses = [json.loads(l) for l in out.getvalue().splitlines()]
    assert len(responses) == 5
    assert responses[0]["error"]["code"] == -32700
    assert responses[1]["error"]["code"] == -32600
    assert responses[2]["result"]["protocolVersion"] == "2024-11-05"
    exec_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert responses[3]["result"]["isError"] is False
    assert exec_payload["rows"][0]["id"] == "m1"
    expand_payload = json.loads(responses[4]["result"]["content"][0]["text"])
    assert expand_payload["text"] == "ok"
    assert mcp_server.main(["--help"]) == 0
    assert mcp_server.main(["--bad"]) == 2
    monkeypatch.setattr(sys, "argv", ["multi-cli-mcp"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert mcp_server.main_entry() == 0

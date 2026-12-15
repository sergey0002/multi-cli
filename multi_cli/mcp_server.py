"""mcp_server.py — MCP-фасад `multi-cli-mcp` (stdio JSON-RPC 2.0, без сети).

Инструменты:

* ``exec_batch`` — запускает `multi-exec` (тот же JSONL, spill, sidecar,
  контракт ответа) и возвращает summary-first результат с бюджетом токенов
  (`mcp.max_tokens`) и курсором (`cursor`/`next_cursor`) для продолжения;
* ``expand`` — читает сохранённый spill-канал по id (`stdout`/`stderr`/`read`/
  `view`/`errors`) с байтовым окном (`offset`) и лимитами
  (`mcp.max_bytes`, `mcp.max_tokens`).

Протокол: построчный JSON-RPC 2.0 на stdin/stdout (только протокол в stdout;
диагностика — в stderr). Секреты не маскируются (конституция 2.6): результат —
данные, доступ ограничен правами spill.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import __version__, tokens

PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
DEFAULT_PROTOCOL = "2025-06-18"
CHANNELS = ("stdout", "stderr", "read", "view", "errors")
TOOL_NAMES = ("exec_batch", "expand")


class McpError(Exception):
    """Ошибка аргументов/инструмента (возвращается как isError-результат)."""


def _schema_tools() -> list[dict]:
    return [
        {
            "name": "exec_batch",
            "description": ("Batch-run commands and file reads through multi-exec; "
                            "returns summary-first JSON with meta, rows and cursor."),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "commands": {"type": "array", "items": {
                        "oneOf": [{"type": "string"}, {
                            "type": "object",
                            "properties": {"id": {"type": "string"},
                                           "cmd": {"type": "string"}},
                            "required": ["cmd"]}]}},
                    "reads": {"type": "array", "items": {
                        "oneOf": [{"type": "string"}, {
                            "type": "object",
                            "properties": {"id": {"type": "string"},
                                           "file": {"type": "string"},
                                           "offset": {"type": "integer"},
                                           "limit": {"type": "integer"}},
                            "required": ["file"]}]}},
                    "detail": {"type": "string",
                               "enum": ["meta", "preview", "full"]},
                    "timeout": {"type": "number"},
                    "cursor": {"type": "integer", "minimum": 0},
                },
            },
        },
        {
            "name": "expand",
            "description": ("Read a saved spill channel by id with offset and "
                            "size/token limits."),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "channel": {"type": "string", "enum": list(CHANNELS)},
                    "offset": {"type": "integer", "minimum": 0},
                },
                "required": ["id"],
            },
        },
    ]


def _mcp_cfg(cfg: dict | None) -> dict:
    if not isinstance(cfg, dict):
        return {}
    value = cfg.get("mcp")
    return value if isinstance(value, dict) else {}


def _limit(cfg: dict | None, key: str, default: int) -> int:
    raw = _mcp_cfg(cfg).get(key, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _run_exec(argv: list[str]) -> tuple[int, str, str]:
    root = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ)
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = root if not old else root + os.pathsep + old
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "multi_cli.exec", *argv],
            capture_output=True, text=True, env=env)
    except OSError as exc:
        raise McpError(f"multi-exec failed to start: {exc}") from exc
    return proc.returncode, proc.stdout, proc.stderr


def _command_specs(commands: object, reads: object) -> list[str]:
    if not isinstance(commands, list):
        raise McpError("commands must be an array")
    if not isinstance(reads, list):
        raise McpError("reads must be an array")
    if not commands and not reads:
        raise McpError("commands or reads required")
    args: list[str] = []
    for index, item in enumerate(commands, 1):
        if isinstance(item, str):
            ident, cmd = f"c{index}", item
        elif isinstance(item, dict):
            cmd = item.get("cmd")
            ident = item.get("id") or f"c{index}"
            if not isinstance(cmd, str) or not cmd.strip():
                raise McpError(f"commands[{index - 1}].cmd must be non-empty string")
            if not isinstance(ident, str):
                raise McpError(f"commands[{index - 1}].id must be string")
        else:
            raise McpError(f"commands[{index - 1}] must be string or object")
        args.extend(["--cmd", f"id={ident} :: {cmd}"])
    for index, item in enumerate(reads, 1):
        if isinstance(item, str):
            ident, spec = f"r{index}", item
        elif isinstance(item, dict):
            path = item.get("file")
            if not isinstance(path, str) or not path:
                raise McpError(f"reads[{index - 1}].file must be non-empty string")
            ident = item.get("id") or f"r{index}"
            if not isinstance(ident, str):
                raise McpError(f"reads[{index - 1}].id must be string")
            spec = f"{path} +{item.get('offset', 1)} {item.get('limit', 100)}"
        else:
            raise McpError(f"reads[{index - 1}] must be string or object")
        args.extend(["--read", f"id={ident} :: {spec}"])
    return args


def _paginate(rows: list[dict], meta: dict, cursor: int,
              max_tokens: int) -> dict:
    if cursor < 0:
        raise McpError("cursor must be >= 0")
    total = len(rows)
    start = min(cursor, total)
    if max_tokens <= 0:
        selected = rows[start:]
        nxt = None
    else:
        selected = []
        for index in range(start, total):
            trial = selected + [rows[index]]
            payload = {"rows": trial, "meta": meta}
            if selected and tokens.count(
                    json.dumps(payload, ensure_ascii=False)) > max_tokens:
                break
            selected.append(rows[index])
        nxt = start + len(selected)
        if nxt >= total:
            nxt = None
    return {"rows": selected, "meta": meta, "cursor": start,
            "next_cursor": nxt, "total_rows": total,
            "truncated": nxt is not None}


def _tool_exec_batch(args: dict, cfg: dict | None) -> dict:
    if not isinstance(args, dict):
        raise McpError("arguments must be an object")
    commands = args.get("commands", [])
    reads = args.get("reads", [])
    detail = args.get("detail", "meta")
    if detail not in ("meta", "preview", "full"):
        raise McpError("detail must be meta|preview|full")
    timeout = args.get("timeout")
    cursor = args.get("cursor", 0)
    if isinstance(cursor, bool) or not isinstance(cursor, int):
        raise McpError("cursor must be an integer")
    argv = _command_specs(commands, reads)
    argv.extend(["--detail", detail])
    if timeout is not None:
        argv.extend(["--timeout", str(timeout)])
    rc, stdout, stderr = _run_exec(argv)
    if rc not in (0, 1):
        detail_text = (stderr or stdout).strip()[:300]
        raise McpError(f"multi-exec rc={rc}: {detail_text}")
    rows: list[dict] = []
    meta: dict = {}
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise McpError(f"invalid JSONL from multi-exec: {exc}") from exc
        if isinstance(obj, dict) and "_meta" in obj:
            value = obj["_meta"]
            meta = value if isinstance(value, dict) else {}
        elif isinstance(obj, dict):
            rows.append(obj)
    max_tokens = _limit(cfg, "max_tokens", 4000)
    return _paginate(rows, meta, cursor, max_tokens)


def _decode_capped(chunk: bytes, max_tokens: int) -> tuple[str, int]:
    text = chunk.decode("utf-8", errors="replace")
    if max_tokens <= 0 or tokens.count(text) <= max_tokens:
        return text, len(chunk)
    lo, hi = 1, len(chunk)
    best_text, best_len = "", 0
    while lo <= hi:
        mid = (lo + hi) // 2
        trial = chunk[:mid].decode("utf-8", errors="replace")
        if tokens.count(trial) <= max_tokens:
            best_text, best_len = trial, mid
            lo = mid + 1
        else:
            hi = mid - 1
    return best_text, best_len


def _tool_expand(args: dict, cfg: dict | None) -> dict:
    if not isinstance(args, dict):
        raise McpError("arguments must be an object")
    ident = args.get("id")
    if not isinstance(ident, str) or not ident:
        raise McpError("id must be non-empty string")
    channel = args.get("channel", "stdout")
    if channel not in CHANNELS:
        raise McpError(f"channel must be one of: {', '.join(CHANNELS)}")
    offset = args.get("offset", 0)
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise McpError("offset must be integer >= 0")
    from . import store
    path = store.day_dir() / f"{store.storage_id(ident)}.{channel}"
    if not path.is_file():
        raise McpError(f"spill not found: id={ident} channel={channel}")
    raw = path.read_bytes()
    total = len(raw)
    if offset >= total:
        return {"id": ident, "channel": channel, "offset": offset,
                "bytes": 0, "total_bytes": total, "truncated": False,
                "next_offset": None, "text": ""}
    max_bytes = _limit(cfg, "max_bytes", 16000)
    max_tokens = _limit(cfg, "max_tokens", 4000)
    chunk = raw[offset:] if max_bytes <= 0 else raw[offset:offset + max_bytes]
    text, used = _decode_capped(chunk, max_tokens)
    next_offset = offset + used
    truncated = next_offset < total
    return {"id": ident, "channel": channel, "offset": offset,
            "bytes": used, "total_bytes": total, "truncated": truncated,
            "next_offset": next_offset if truncated else None, "text": text}


def _call_tool(name: object, args: object, cfg: dict | None) -> dict:
    if not isinstance(name, str) or name not in TOOL_NAMES:
        return {"content": [{"type": "text", "text": json.dumps(
            {"error": f"unknown tool: {name!r}"}, ensure_ascii=False)}],
            "isError": True}
    if not isinstance(args, dict):
        args = {}
    try:
        if name == "exec_batch":
            payload = _tool_exec_batch(args, cfg)
        else:
            payload = _tool_expand(args, cfg)
        return {"content": [{"type": "text", "text": json.dumps(
            payload, ensure_ascii=False)}], "isError": False}
    except Exception as exc:
        return {"content": [{"type": "text", "text": json.dumps(
            {"error": str(exc)}, ensure_ascii=False)}], "isError": True}


def _error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": code, "message": message}}


def dispatch(req: dict, cfg: dict | None = None) -> dict | None:
    req_id = req.get("id")
    method = req.get("method")
    if not isinstance(method, str):
        return _error(req_id, -32600, "Invalid Request")
    if req_id is None:
        return None  # notification (initialize/initialized/cancel и т.п.)
    params = req.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error(req_id, -32602, "params must be an object")
    if method == "initialize":
        client = params.get("protocolVersion")
        version = client if client in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "multi-cli", "version": __version__},
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id,
                "result": {"tools": _schema_tools()}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments", {})
        return {"jsonrpc": "2.0", "id": req_id,
                "result": _call_tool(name, arguments, cfg)}
    return _error(req_id, -32601, f"Method not found: {method}")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        if args[0] in ("-h", "--help"):
            print("Usage: multi-cli-mcp  (stdio JSON-RPC 2.0; tools: exec_batch, expand)")
            return 0
        print(f"multi-cli-mcp: unknown argument: {args[0]}", file=sys.stderr)
        return 2
    from . import config
    cfg = config.load_settings()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            resp = _error(None, -32700, "Parse error")
        else:
            if not isinstance(req, dict):
                resp = _error(None, -32600, "Invalid Request")
            else:
                resp = dispatch(req, cfg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main_entry() -> int:
    return main()

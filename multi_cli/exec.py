"""exec.py — пакетный запуск N команд и чтений с spill-выводом.

Entry point: python3 -m multi_cli.exec
"""
import hashlib
import io
from datetime import date, datetime, time as datetime_time, timezone
import json
import os
import re
import signal
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import cli as cli_mod
from . import config
from . import errlog
from . import hints
from . import rowview
from . import session as session_mod
from . import store


PARALLEL_ALLOW = re.compile(
    r'^(rg|grep|git (log|diff|show|blame|status)|php -l|php -m|php --version'
    r'|ls|cat|head|tail|wc|file|stat'
    r'|python3 \.doc/jsondoc_scripts/jsondoc\.py (get|batch))([ \t]|$)'
)

# Ключи cfg, не влияющие на содержимое view: исключаются из контекста дедупа,
# чтобы смена проекции вывода не инвалидировала найденные дубли.
_DEDUP_CFG_EXCLUDE = ("_validated_reads", "row", "_row", "_detail",
                      "_batch_id", "_session")


def _identity_cfg() -> dict:
    """Идентичность прогона для метрик (standalone-режимы без общего cfg)."""
    return {"_batch_id": uuid.uuid4().hex, "_session": session_mod.detect()}

USAGE = """\
Usage: multi-exec [--input FILE] [--cmd "id=X :: command"]...
  [--read "id=X :: path [+offset] [limit]"]...
  [--mode sequential|parallel] [--timeout SEC]
  [--require "ID=ID[,ID]"]... [--stop-on-error]
  [--expect "ID=text"]... [--expect-re "ID=regex"]...
  [--raw] [--lossless] [--detail meta|preview|full] [--gain]
  [--expand ID [--view] [--bytes|--text] [--group N]]
  [--filter "|word|word"] [--since DATE] [--until DATE] [--attr key=value]...
  [--symbols FILE] [--row compact|full]
Exit: 0 all ok, 1 at least one failed or skipped (full JSON), 2 batch error.

--require ID=DEP[,DEP]: item ID runs only when all DEP have status=ok
  (DEP before ID in batch). Otherwise status=skipped, skipped_by=[DEP...].
--stop-on-error: after first non-ok item, rest status=skipped.
--expect ID=text / --expect-re ID=regex: item output (stdout+stderr or read)
  must contain substring/match; otherwise status=error, expect_failed=[...].
  Checked only for status=ok; empty/unavailable output = failure.
--require and --stop-on-error incompatible with --mode parallel.

Output settings (tail_lines_error, tail_lines_ok, keep_days, truncate_line,
timeout, max_output, ratio_gate, preview_*) - in multi-cli.json or MULTI_CLI_CONFIG.
"""


def _parallel_safe(probe: str) -> bool:
    """Conservative guard, not a sandbox for arbitrary CLI flags/config."""
    from .plugins import _pre
    import shlex
    if not PARALLEL_ALLOW.match(probe.strip()) or _pre.deny_reason(probe):
        return False
    try:
        tokens = shlex.split(probe)
    except ValueError:
        return False
    # These flags explicitly write files or execute helpers. Other flags and
    # external program configuration can still cause effects; see README.
    blocked = {'--output', '--ext-diff', '--textconv', '--pre', '--pre-glob'}
    return not any(t.split('=', 1)[0] in blocked for t in tokens[1:])


def _parse_entry(s: str) -> tuple[str | None, str | None]:
    m = re.match(r'\s*id\s*=\s*([^:]+?)\s*::\s*(.*)$', s or '', re.S)
    if not m:
        return None, None
    return m.group(1).strip(), m.group(2).strip()


def _parse_read(spec: str, *, strict: bool = False) -> tuple[str, int, int, bool]:
    """path [+offset] [limit] [signatures]. offset с плюсом как в плане."""
    raw_spec = spec.strip()
    # A complete existing path wins over the legacy unquoted mini-syntax.
    if os.path.isfile(raw_spec):
        return raw_spec, 1, 100, False
    # Support unquoted spaces when an existing path is followed by a window.
    match = re.match(r"^(.*?)\s+((?:\+\S+(?:\s+\S+){0,2})|signatures)$", raw_spec)
    if match and os.path.isfile(match.group(1)):
        raw_spec = shlex.quote(match.group(1)) + " " + match.group(2)
    try:
        parts = shlex.split(raw_spec)
    except ValueError:
        if strict:
            raise ValueError("unbalanced quotes in read specification")
        parts = raw_spec.split()
    if not parts:
        if strict:
            raise ValueError("read path must not be empty")
        return "", 1, 100, False
    path = parts[0]
    if strict and (not path or "\x00" in path):
        raise ValueError("read path must be nonempty and contain no NUL")
    signatures = "signatures" in parts[1:]
    off = 1
    lim = 100
    rest = [p for p in parts[1:] if p != "signatures"]
    if strict:
        if parts[1:].count("signatures") > 1:
            raise ValueError("duplicate signatures")
        remaining = list(rest)
        if remaining and remaining[0].startswith('+'):
            offset_arg = remaining.pop(0)[1:]
            if not offset_arg.isascii() or not offset_arg.isdecimal() or int(offset_arg) < 1:
                raise ValueError("offset must be +positive integer")
        if remaining:
            limit_arg = remaining.pop(0)
            if not limit_arg.isascii() or not limit_arg.isdecimal() or int(limit_arg) < 1:
                raise ValueError("limit must be a positive integer")
        if remaining:
            raise ValueError("too many read arguments")
    if rest and rest[0].startswith('+'):
        try:
            off = int(rest[0][1:])
            rest = rest[1:]
        except ValueError:
            pass
    if rest:
        try:
            lim = int(rest[0])
        except ValueError:
            pass
    return path, max(1, off), max(1, lim), signatures


def _add_require(gates: dict, target: str, deps: list[str]) -> None:
    slot = gates.setdefault("require", {})
    bucket = slot.setdefault(target, [])
    for dep in deps:
        if dep not in bucket:
            bucket.append(dep)


def _add_expect(gates: dict, target: str, kind: str, expr: str) -> None:
    slot = gates.setdefault("expect", {})
    bucket = slot.setdefault(target, [])
    bucket.append((kind, expr))


def _parse_gate_entry(entry: str, flag: str) -> tuple[str, str]:
    """`ID=value` → (ID, value). Both parts must be nonempty."""
    if "=" not in entry:
        raise ValueError(f"{flag} needs ID=value, got: {entry!r}")
    target, value = entry.split("=", 1)
    target = target.strip()
    if not target or not value.strip():
        raise ValueError(f"{flag} needs a nonempty id and value, got: {entry!r}")
    return target, value


def _parse_gates(values: dict, gates: dict) -> None:
    """CLI-флаги --require/--expect/--expect-re → gates."""
    for entry in values["--require"]:
        target, value = _parse_gate_entry(entry, "--require")
        deps = [d.strip() for d in value.split(",") if d.strip()]
        if not deps:
            raise ValueError(f"--require needs at least one dependency: {entry}")
        _add_require(gates, target, deps)
    for entry in values["--expect"]:
        target, value = _parse_gate_entry(entry, "--expect")
        _add_expect(gates, target, "text", value)
    for entry in values["--expect-re"]:
        target, value = _parse_gate_entry(entry, "--expect-re")
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"--expect-re bad regex for {target}: {exc}")
        _add_expect(gates, target, "regex", value)


def _needs_output_path(row: dict) -> bool:
    """Нужен ли подсказке путь к файлу: нет ни inline-текста, ни view."""
    if row.get("_passthrough") or row.get("view"):
        return False
    meta = row.get("stdout")
    return (isinstance(meta, dict) and bool(meta.get("path"))
            and not meta.get("text"))


def _apply_passthrough(results: list[dict], cfg: dict, values: dict) -> None:
    """4.20: одиночная короткая команда без digest — исходный текст inline.

    digest приоритетнее: если плагин опубликовал view, pass-through не нужен.
    Оригинал остаётся в spill (4.20.3), поэтому ``keep_spill=false`` не
    применяется (иначе ``--expand`` потерял бы данные).
    """
    pt = cfg.get("passthrough")
    if not isinstance(pt, dict) or not pt.get("enabled", True):
        return
    if not pt.get("keep_spill", True):
        return
    if values.get("--raw"):
        return
    if values.get("--filter") or cfg.get("_filter"):
        return
    if cfg.get("_detail", "meta") != "meta":
        return
    from . import rowview as _rv
    if not _rv.compact_enabled(cfg):
        return
    if pt.get("single_position_only", True) and len(results) != 1:
        return
    from . import rowview
    from .plugins import _engine, _generic
    limit = int(pt.get("max_bytes", 1500) or 0)
    for row in results:
        if (row.get("view") or row.get("source_error") or row.get("binary")
                or (row.get("processing") or {}).get("state") == "skipped_no_answer"):
            continue
        meta = row.get("stdout")
        if not isinstance(meta, dict) or meta.get("text") or meta.get("dup_of"):
            continue
        size = int(meta.get("bytes") or 0)
        if size <= 0 or size > limit or not meta.get("path"):
            continue
        text = rowview._inline_text(meta["path"], limit)
        if text is None:
            continue
        text = _generic.ansi_strip(text)
        text, _ = _engine._safe_list_keep_rows(text)
        row.pop("view", None)
        row.pop("original", None)
        row["_passthrough_text"] = text
        row["hint"] = ""
        proc = row.setdefault("processing", {})
        proc["state"] = "passthrough_inline"
        applied = proc.setdefault("applied", [])
        if "passthrough_inline" not in applied:
            applied.append("passthrough_inline")
        row["_passthrough"] = True


def _validate_gates(gates: dict, items: list[tuple[str, str, str]]) -> str | None:
    """Проверить ссылки и порядок до запуска любой позиции."""
    order = {id_: idx for idx, (_, id_, _) in enumerate(items)}
    for target, deps in (gates.get("require") or {}).items():
        if target not in order:
            return f"--require: unknown id {target}"
        for dep in deps:
            if dep not in order:
                return f"--require: unknown dependency {dep} for {target}"
            if dep == target:
                return f"--require: id {target} cannot depend on itself"
            if order[dep] > order[target]:
                return (f"--require: {dep} must appear before {target} "
                        f"(batch order is the CLI order)")
    for target in (gates.get("expect") or {}):
        if target not in order:
            return f"--expect: unknown id {target}"
    return None


def _row_text(row: dict) -> str:
    """Текст каналов row для --expect (stdout+stderr либо read)."""
    parts: list[str] = []
    for channel in ("stdout", "stderr", "read"):
        meta = row.get(channel)
        if not isinstance(meta, dict):
            continue
        path = meta.get("path")
        if path:
            text = _read_text(path)
            if text:
                parts.append(text)
            continue
        sha = meta.get("sha256")
        if sha and meta.get("dup_of"):
            try:
                raw = store.object_path(sha).read_bytes()
            except (OSError, ValueError):
                continue
            parts.append(raw.decode("utf-8", errors="replace"))
    return "\n".join(parts)


def _apply_expect(row: dict, checks: list[tuple[str, str]] | None) -> None:
    """Проверить ожидания по выводу; провал превращает ok в error."""
    if not checks or row.get("status") != "ok":
        return
    text = _row_text(row)
    failed = []
    for kind, expr in checks:
        if kind == "text":
            matched = expr in text
        else:
            matched = re.search(expr, text) is not None
        if not matched:
            failed.append({"kind": kind, "expr": expr})
    if not failed:
        return
    row["status"] = "error"
    row["expect_failed"] = failed
    detail = "; ".join(f"{f['kind']}:{f['expr']}" for f in failed)
    row["hint"] = (f"{row.get('hint', '')} expected output not found: {detail}").strip()


def _skipped_row(id_: str, spec: str, blockers: list[str], reason: str) -> dict:
    return {
        "id": id_,
        "cmd": spec,
        "status": "skipped",
        "exit": None,
        "ms": 0,
        "timeout": False,
        "skipped_by": list(blockers),
        "skipped_reason": reason,
        "processing": {"plugin": "none", "applied": [], "defaults_used": False,
                       "ratio": 1.0, "state": "skipped_requirement"},
        "hint": f"not run: {reason} ({', '.join(blockers)})",
    }


def _item_error_row(id_: str, spec: str, exc: Exception) -> dict:
    """Строка ошибки одной позиции: исключение не прерывает батч (§3.3)."""
    errlog.log("exec", "item_error", f"{type(exc).__name__}: {exc}", id=id_)
    return {"id": id_, "cmd": spec, "cmd_executed": spec, "status": "error",
            "exit": 1, "ms": 0, "timeout": False,
            "stdout": None, "stderr": None, "read": None,
            "error": f"{type(exc).__name__}: {exc}",
            "hint": "batch item failed; fields: error, id"}


def _detect_status(exit_code: int, timed_out: bool) -> str:
    if timed_out:
        return "timeout"
    if exit_code == 0:
        return "ok"
    return "error"


def _with_id_lock(id_: str, spec: str, cfg: dict, run) -> dict:
    # Lock before clearing any previous channels or executing a command.
    try:
        fd = store.acquire_id_lock(id_)
    except OSError as exc:
        return {"id": id_, "cmd": spec, "status": "error", "exit": 1,
                "ms": 0, "timeout": False, "stdout": None, "stderr": None,
                "read": None, "error": f"cannot lock id: {exc}",
                "hint": "id lock unavailable; holder: active run"}
    if fd is None:
        return {"id": id_, "cmd": spec, "status": "error", "exit": 1,
                "ms": 0, "timeout": False, "stdout": None, "stderr": None,
                "read": None, "error": "id is already in use",
                "hint": "id in use by active run"}
    try:
        return run(id_, spec, cfg)
    finally:
        store.release_id_lock(fd)


def _line_count(text: str) -> int:
    """Число строк канала (пустой канал — 0)."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _raw_plugins_enabled(cfg: dict) -> bool:
    """raw.plugins=true: --raw обходит rewrite/дедуп, но оставляет пост-обработку."""
    raw = cfg.get("raw")
    return bool(isinstance(raw, dict) and raw.get("plugins"))


def _run_cmd(id_: str, cmd: str, cfg: dict) -> dict:
    row = _with_id_lock(id_, cmd, cfg, _run_cmd_locked)
    from .plugins import _metrics
    _metrics.record_row(row, cfg, source="cmd")
    return row


def _snapshot_duplicate(dup: dict | None, body: bytes, channel: str) -> dict | None:
    """Create independent content-addressed body/view snapshots for a ref."""
    if dup is None:
        return None
    from .plugins import _dedup
    sha = hashlib.sha256(body).hexdigest()
    valid, view = _dedup.candidate_view(dup, sha, channel)
    if not valid:
        return None
    if channel == "read":
        # An older read view (or a failed run with no view) can predate the
        # marker guard. Reprocess rather than publishing it through a new ref.
        from .plugins._engine import SAFE_PATTERNS
        presented = view if view is not None else body
        if any(pattern.encode("utf-8") in presented for pattern in SAFE_PATTERNS):
            return None
    try:
        body_sha = store.snapshot(body)
        view_sha = store.snapshot(view) if view is not None else None
    except OSError:
        # Snapshot creation is an optimization: fall back to ordinary spill.
        return None
    return {"version": 2, "id": dup["id"], "channel": channel,
            "sha256": body_sha, "view_sha256": view_sha}


def _snapshot_view(ref: dict, plugin: str) -> dict | None:
    sha = ref["view_sha256"]
    if sha is None:
        return None
    path = store.object_path(sha)
    raw = path.read_bytes()
    fmt = "answer" if raw.startswith(b"verdict:") else "lines"
    return {"path": str(path.resolve()), "bytes": len(raw),
            "lines": raw.count(b"\n") + (1 if raw and not raw.endswith(b"\n") else 0),
            "sha256": sha, "based_on": ref["sha256"],
            "plugin": plugin, "format": fmt, "applied": ["dedup_ref"]}


def _run_cmd_locked(id_: str, cmd: str, cfg: dict) -> dict:
    """Выполнить команду (с фазой pre), spill вывода, обработать view."""
    from . import plugins
    store.clear_spills(id_)
    t0 = time.time()
    timeout = cfg.get("timeout", 60)
    truncate_line = config.token_limit(cfg, "truncate_line_tokens",
                                      "truncate_line", 75)
    tail_err = cfg.get("tail_lines_error", 5)
    tail_ok = cfg.get("tail_lines_ok", 0)
    tail_threshold = cfg.get("tail_lines_threshold", 3)
    timed_out = False
    output_incomplete = False

    from .plugins import _dedup

    pre = plugins.pre_rewrite(cmd, cfg)
    exec_cmd = pre["exec"]
    if cfg.get("_raw"):
        exec_cmd = cmd
        pre = {"exec": cmd, "applied": ["raw_bypass"],
               "plugin": "generic", "defaults_used": False}

    try:
        p = subprocess.Popen(["bash", "-c", exec_cmd],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
        try:
            out_bytes, err_bytes = p.communicate(timeout=timeout or None)
            exit_code = p.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # The group already exited in the timeout race.
            try:
                # A descendant can leave the process group while retaining a
                # pipe. Never wait indefinitely for that unrelated writer.
                out_bytes, err_bytes = p.communicate(timeout=0.5)
            except subprocess.TimeoutExpired as drain:
                out_bytes, err_bytes = drain.output or b"", drain.stderr or b""
                output_incomplete = True
                p.stdout.close()
                p.stderr.close()
                try:
                    p.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass  # An uninterruptible parent must not block the wrapper.
            exit_code = 124
        out = out_bytes.decode("utf-8", errors="replace")
        err = err_bytes.decode("utf-8", errors="replace")
    except Exception as e:
        exit_code = 1
        out = ""
        err = str(e)
        out_bytes, err_bytes = b"", err.encode("utf-8")
    ms = int((time.time() - t0) * 1000)

    status = _detect_status(exit_code, timed_out)

    # --- C6.1 дедуп: идентичный stdout уже в индексе дня? ---
    sha = hashlib.sha256(out_bytes).hexdigest()
    # View зависит от команды, плагина и настроек, а не только от stdout.
    dedup_cfg = {key: value for key, value in cfg.items()
                 if key not in _DEDUP_CFG_EXCLUDE}
    context = hashlib.sha256(json.dumps(
        {"cmd": cmd, "exec": exec_cmd, "cfg": dedup_cfg}, sort_keys=True,
        ensure_ascii=False, default=str).encode()).hexdigest()
    dup = None
    from .plugins import _critical
    plugin_overrides = cfg.get("plugins") or {}
    plugin_settings = (plugin_overrides.get(pre["plugin"], {})
                       if isinstance(plugin_overrides, dict) else {})
    plugin_settings = plugin_settings if isinstance(plugin_settings, dict) else {}
    # A duplicate reference cannot reconstruct filter counts or attributes.
    # Preserve those semantics by processing each such result independently.
    metadata_sensitive = bool(cfg.get("_filter") or cfg.get("filter")
                              or plugin_settings.get("filter") or cfg.get("_attrs")
                              or cfg.get("_since") or cfg.get("_until"))
    if (not metadata_sensitive and not cfg.get("_raw") and _dedup.dedup_enabled(cfg)
            and out.strip() and out.encode("utf-8") == out_bytes
            and "\x00" not in out and not err and not _critical.find_critical(out)
            and not _critical.find_success_diagnostics(out)
            and status == "ok"):
        dup = _dedup.lookup(sha, "stdout", _dedup.ttl_from(cfg),
                            current_id=id_, context=context)
    ref = _snapshot_duplicate(dup, out_bytes, "stdout")
    if ref is not None:
        prev = ref["id"]
        row = {
            "id": id_,
            "cmd": cmd,
            "cmd_executed": exec_cmd,
            "status": status,
            "exit": exit_code,
            "ms": ms,
            "stdout": {"dup_of": prev, "sha256": sha,
                       "lines": out.count("\n") + (0 if out.endswith("\n") or not out else 1),
                       "bytes": len(out.encode()), "path": None},
            "stderr": {"path": None, "bytes": 0, "lines": 0,
                       "sha256": _dedup.sha256_text("")},
            "timeout": timed_out,
            "processing": {"plugin": pre["plugin"],
                           "applied": list(pre["applied"]) + ["dedup"],
                           "defaults_used": pre["defaults_used"],
                           "ratio": 1.0, "state": "skipped_duplicate"},
            "hint": f"same output as id={prev}; dup_of: {prev}",
        }
        # §6.20: решение из row без чтения view — snapshot-ref хранит
        # verdict/counts источника (контекст cmd+cfg гарантирует тот же ответ).
        if dup.get("verdict") is not None:
            row["processing"]["verdict"] = dup["verdict"]
        if isinstance(dup.get("counts"), dict):
            row["processing"]["counts"] = dup["counts"]
        store.spill(id_, "ref", json.dumps(ref))
        if pre["plugin"].startswith(("test/", "lint/", "build/", "pkg/")):
            empty_errors = store.spill(id_, "errors", "")
            row["errors"] = {"count": 0, "file": empty_errors["path"]}
        view_meta = _snapshot_view(ref, row["processing"]["plugin"])
        if view_meta is not None:
            row["view"] = view_meta
            row["processing"]["ratio"] = round(view_meta["bytes"] / len(out_bytes), 3)
        return row

    stdout_meta = store.spill(id_, "stdout", out_bytes)
    stderr_meta = store.spill(id_, "stderr", err_bytes)

    row = {
        "id": id_,
        "cmd": cmd,
        "cmd_executed": exec_cmd,
        "status": status,
        "exit": exit_code,
        "ms": ms,
        "stdout": stdout_meta,
        "stderr": stderr_meta,
        "timeout": timed_out,
        "processing": {
            "plugin": pre["plugin"],
            "applied": list(pre["applied"]),
            "defaults_used": pre["defaults_used"],
            "ratio": 1.0,
            "state": "applied",
        },
    }
    if output_incomplete:
        row["output_incomplete"] = True
        row["output_incomplete_reason"] = "pipes remained open after timeout"
    if cfg.get("_filter"):
        row["filter_expr"] = cfg["_filter"]
    if cfg.get("_since") or cfg.get("_until") or cfg.get("_attrs"):
        row["attrs"] = dict(cfg.get("_attrs") or {})
        if cfg.get("_since"):
            row["attrs"]["since"] = cfg["_since"]
        if cfg.get("_until"):
            row["attrs"]["until"] = cfg["_until"]

    if not cfg.get("_raw") or _raw_plugins_enabled(cfg):
        row = plugins.process(row, cfg)
        row.pop("_mc_processed", None)
    else:
        row["processing"]["state"] = "raw_bypass"
    row.setdefault("hint", "")

    # индексируем (кроме секретов/protected) — C6.1
    if (not metadata_sensitive and not cfg.get("_raw") and _dedup.dedup_enabled(cfg)
            and out.strip() and out.encode("utf-8") == out_bytes
            and "\x00" not in out and not err and not _critical.find_critical(out)
            and not _critical.find_success_diagnostics(out)
            and status == "ok" and row["processing"]["state"] != "skipped_protected"):
        from .plugins import _engine as _eng
        skip = _eng._has_secret(out)
        _dedup.record(id_, "stdout", sha, skip=skip, context=context,
                      verdict=row["processing"].get("verdict"),
                      counts=row["processing"].get("counts"))

    if status in ("error", "timeout") and err_bytes:
        # The sidecar only indexes recognized lines; point to the complete
        # diagnostic channel even when a compact view omits source context.
        diagnostic_hint = f"captured stderr: {stderr_meta['path']}"
        row["hint"] = (row.get("hint", "") + " " + diagnostic_hint).strip()
    if status in ("error", "timeout") and err.strip():
        stderr_meta["tail"] = cli_mod.tail_lines(err, tail_err, truncate_line)
    if status == "ok" and tail_ok > 0:
        # tail_lines_threshold: хвост публикуется только для каналов длиннее
        # порога (короткий вывод и так виден целиком).
        if out.strip() and _line_count(out) > tail_threshold:
            stdout_meta["tail"] = cli_mod.tail_lines(out, tail_ok, truncate_line)
        if err.strip() and _line_count(err) > tail_threshold:
            stderr_meta["tail"] = cli_mod.tail_lines(err, tail_ok, truncate_line)

    return row


def _dedup_lookup_secret(text: str) -> bool:
    """Секреты не индексируются (C6.1)."""
    from .plugins import _engine as _eng
    return _eng._has_secret(text)


def _run_read(id_: str, spec: str, cfg: dict) -> dict:
    row = _with_id_lock(id_, spec, cfg, _run_read_locked)
    from .plugins import _metrics
    _metrics.record_row(row, cfg, source="read")
    return row


def _run_read_locked(id_: str, spec: str, cfg: dict) -> dict:
    """Прочитать файл со срезом, spill, вернуть row."""
    t0 = time.time()
    validated = cfg.get("_validated_reads") or {}
    parsed = validated.get(id_)
    path, off, lim, signatures = parsed if parsed is not None else _parse_read(spec)
    try:
        with open(path, "rb") as f:
            dates = cfg.get("_date_epochs") or {}
            if dates:
                mtime = os.fstat(f.fileno()).st_mtime
                if (("since" in dates and mtime < dates["since"])
                        or ("until" in dates and mtime >= dates["until"] + 1)):
                    # A successful skip replaces this ID's previous result, so
                    # --expand cannot expose stale contents as the filtered read.
                    store.clear_spills(id_)
                    return {"id": id_, "cmd": spec, "cmd_executed": spec,
                            "status": "ok", "exit": 0, "timeout": False,
                            "ms": int((time.time() - t0) * 1000), "file": path,
                            "hint": "mtime outside --since/--until range",
                            "read": {"path": None, "bytes": 0, "lines": 0,
                                     "sha256": None}, "skipped": "mtime",
                            "processing": {"plugin": "read", "applied": ["mtime_filter"],
                                           "defaults_used": False, "ratio": 1.0,
                                           "state": "skipped_mtime"}}
            raw = f.read()
    except FileNotFoundError:
        return {
            "id": id_,
            "cmd": spec,
            "cmd_executed": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "timeout": False,
            "read": None,
            "file": path,
            "error": "not found",
            "hint": f"read path: {path}",
        }
    except Exception as e:
        return {
            "id": id_,
            "cmd": spec,
            "cmd_executed": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "timeout": False,
            "read": None,
            "file": path,
            "error": str(e),
            "hint": f"read path: {path}",
        }

    try:
        text = raw.decode("utf-8")
        binary = "\x00" in text
    except UnicodeDecodeError:
        text = ""
        binary = True
    if binary:
        if signatures or off != 1 or lim != 100:
            return {"id": id_, "cmd": spec, "cmd_executed": spec, "status": "error", "exit": 1,
                    "ms": 0, "timeout": False, "read": None, "file": path,
                    "hint": "binary file: default read window saves binary.path",
                    "error": "binary file does not support line windows or signatures"}
        store.clear_spills(id_)
        saved = store.spill(id_, "binary", raw)
        return {"id": id_, "cmd": spec, "cmd_executed": spec, "status": "ok", "exit": 0,
                "timeout": False, "ms": int((time.time() - t0) * 1000), "file": path,
                "read": {"path": None, "bytes": len(raw), "lines": 0,
                         "sha256": saved["sha256"]},
                "binary": saved, "content_hash": "sha256:" + saved["sha256"],
                "processing": {"plugin": "read", "applied": ["binary_metadata"],
                               "defaults_used": False, "ratio": 1.0, "state": "binary_metadata"},
                "hint": "Binary content saved exactly at binary.path; no text preview"}
    if signatures:
        # C6.4: --read "path signatures" → оглавление символов
        from . import symbols as sym
        # Reuse the already opened and validated bytes. Reopening by path can
        # race a replacement/deletion and report symbols from a different file.
        lim = min(lim, sym.MAX_ROWS)
        rows, symbol_meta = sym.scan_text(path, text, offset=off, limit=lim)
        total = symbol_meta["total"]
        if off > total and total > 0:
            return {"id": id_, "cmd": spec, "cmd_executed": spec, "status": "error", "exit": 1,
                    "ms": 0, "timeout": False, "read": None, "file": path,
                    "hint": f"total_lines: {total}", "error": "offset beyond EOF",
                    "total_lines": total}
        symbol_meta.update({"offset": off, "limit": lim})
        text = "\n".join(f"{r['line']}: {r['kind']} {r['name']}"
                          for r in rows)
        slice_text = text + ("\n" if text else "")
        ms = int((time.time() - t0) * 1000)
        store.clear_spills(id_)
        read_meta = store.spill(id_, "read", slice_text)
        row = {
            "id": id_, "cmd": spec, "cmd_executed": spec, "status": "ok", "exit": 0,
            "timeout": False, "ms": ms,
            "file": path, "offset": off, "limit": lim, "total_lines": total,
            "read": read_meta, "eof": (off - 1 + len(rows)) >= total,
            "symbols": symbol_meta,
        }
        from . import plugins
        if cfg.get("_raw") and not _raw_plugins_enabled(cfg):
            row["processing"] = {"plugin": "read", "applied": ["raw_bypass"],
                                 "defaults_used": False, "ratio": 1.0, "state": "raw_bypass"}
        else:
            row = plugins.process(row, cfg)
            row.pop("_mc_processed", None)
        row.setdefault("hint", "")
        return row
    # Universal file line endings (LF, CRLF, CR), preserving exact bytes.
    # str.splitlines also splits Unicode separators and control characters,
    # which turns one physical file line into multiple read windows.
    all_lines = io.StringIO(text, newline="").readlines()
    total = len(all_lines)
    if off > total and total > 0:
        return {
            "id": id_,
            "cmd": spec,
            "cmd_executed": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "timeout": False,
            "read": None,
            "file": path,
            "error": "offset beyond EOF",
            "hint": f"total_lines: {total}",
            "total_lines": total,
        }

    # A failed read must not erase a prior successful result with this ID.
    store.clear_spills(id_)
    sl = all_lines[off - 1: off - 1 + lim]
    slice_text = "".join(sl)
    ms = int((time.time() - t0) * 1000)

    # --- C6.1 range_refs: тот же срез уже читали? ---
    from .plugins import _dedup
    slice_sha = _dedup.sha256_text(slice_text)
    dedup_cfg = {key: value for key, value in cfg.items()
                 if key not in _DEDUP_CFG_EXCLUDE}
    context = hashlib.sha256(json.dumps(
        {"path": path, "offset": off, "limit": lim, "total": total, "cfg": dedup_cfg},
        sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    read_filter = (cfg.get("_filter") or cfg.get("filter")
                   or ((cfg.get("plugins") or {}).get("read") or {}).get("filter"))
    if (not cfg.get("_raw") and not read_filter and _dedup.dedup_enabled(cfg)
            and slice_text.strip() and _dedup.range_refs_enabled(cfg)):
        dup = _dedup.lookup(slice_sha, "read", _dedup.ttl_from(cfg),
                            current_id=id_, range_refs=True, context=context)
        ref = _snapshot_duplicate(dup, slice_text.encode("utf-8"), "read")
        if ref is not None:
            prev = ref["id"]
            row = {
                "id": id_, "cmd": spec, "cmd_executed": spec, "status": "ok", "exit": 0,
                "timeout": False, "ms": ms, "file": path, "offset": off, "limit": lim,
                "total_lines": total,
                "eof": (off - 1 + lim) >= total,
                "read": {"dup_of": prev, "sha256": slice_sha,
                         "lines": [off, off + len(sl) - 1] if sl else None,
                         "path": None,
                         "bytes": len(slice_text.encode())},
                "processing": {"plugin": "read",
                               "applied": ["range_ref"],
                               "defaults_used": False, "ratio": 1.0,
                               "state": "skipped_duplicate"},
                "hint": f"already read as id={prev}, "
                        f"lines {off}-{off + max(len(sl) - 1, 0)}",
            }
            store.spill(id_, "ref", json.dumps(ref))
            view_meta = _snapshot_view(ref, "read")
            if view_meta is not None:
                row["view"] = view_meta
                row["processing"]["ratio"] = round(view_meta["bytes"] / len(slice_text.encode()), 3)
            return row

    read_meta = store.spill(id_, "read", slice_text)
    eof = (off - 1 + lim) >= total

    row = {
        "id": id_,
        "cmd": spec,
        "cmd_executed": spec,
        "status": "ok",
        "exit": 0,
        "timeout": False,
        "ms": ms,
        "file": path,
        "offset": off,
        "limit": lim,
        "total_lines": total,
        "read": read_meta,
        "eof": eof,
    }

    if off == 1 and eof:
        row["content_hash"] = "sha256:" + hashlib.sha256(raw).hexdigest()

    from . import plugins
    if cfg.get("_raw") and not _raw_plugins_enabled(cfg):
        row["processing"] = {"plugin": "read", "applied": ["raw_bypass"],
                             "defaults_used": False, "ratio": 1.0, "state": "raw_bypass"}
    else:
        row = plugins.process(row, cfg)
        row.pop("_mc_processed", None)
    row.setdefault("hint", "")
    _dedup.record(id_, "read", slice_sha,
                  lines=[off, off + max(len(sl) - 1, 0)], context=context,
                  skip=(cfg.get("_raw") or not _dedup.dedup_enabled(cfg)
                        or _dedup_lookup_secret(slice_text)))
    return row


def _load_items(values: dict, ordered: list[tuple[str, str]] | None = None,
                gates: dict | None = None) -> list[tuple[str, str, str]]:
    """Собрать items: (kind, id, spec). gates заполняется из --input."""
    items: list[tuple[str, str, str]] = []
    gates = gates if gates is not None else {}

    inp = values["--input"]
    if inp:
        try:
            with open(inp, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as e:
            raise ValueError(f"bad input file: {e}")
        if not isinstance(data, list):
            raise ValueError("input must be a JSON array")
        for el in data:
            if not isinstance(el, dict) or "id" not in el:
                raise ValueError("input items need id")
            id_ = el["id"]
            if not isinstance(id_, str) or not id_.strip():
                raise ValueError("input items need a nonempty string id")
            require = el.get("require")
            if require is not None:
                if isinstance(require, str):
                    require = [require]
                if (not isinstance(require, list)
                        or not all(isinstance(d, str) and d.strip() for d in require)):
                    raise ValueError(f"item {id_} require must be a list of ids")
                _add_require(gates, id_, [d.strip() for d in require])
            for key, kind in (("expect", "text"), ("expect_re", "regex")):
                expr = el.get(key)
                if expr is None:
                    continue
                if not isinstance(expr, str) or not expr:
                    raise ValueError(f"item {id_} {key} must be a nonempty string")
                if kind == "regex":
                    try:
                        re.compile(expr)
                    except re.error as exc:
                        raise ValueError(f"item {id_} expect_re bad regex: {exc}")
                _add_expect(gates, id_, kind, expr)
            if "cmd" in el:
                if not isinstance(el["cmd"], str):
                    raise ValueError(f"item {id_} needs a command string")
                items.append(("cmd", id_, el["cmd"]))
            elif "file" in el:
                if not isinstance(el["file"], str) or not el["file"].strip():
                    raise ValueError(f"item {id_} needs a nonempty file")
                off = el.get("offset", 1)
                lim = el.get("limit", 100)
                try:
                    if (type(off) not in (int, str) or type(lim) not in (int, str)
                            or str(off) != str(int(off)) or str(lim) != str(int(lim))
                            or int(off) < 1 or int(lim) < 1):
                        raise ValueError("invalid range")
                except (ValueError, TypeError):
                    raise ValueError(f"item {id_} offset and limit must be positive integers")
                items.append(
                    ("read", id_, f"{shlex.quote(el['file'])} +{off} {lim}")
                )
            else:
                raise ValueError(f"item {id_} needs cmd or file")

    # Default keeps the historical helper API; main passes exact CLI order.
    if ordered is None:
        ordered = ([('--input', inp)] if inp else []) + [
            ('--cmd', entry) for entry in values['--cmd']
        ] + [('--read', entry) for entry in values['--read']]
    input_items, items = items, []
    for flag, entry in ordered:
        if flag == '--input':
            items.extend(input_items)
            continue
        id_, spec = _parse_entry(entry)
        if flag == '--cmd':
            if not id_:
                raise ValueError("bad --cmd entry: expected id=X :: command")
            items.append(("cmd", id_, spec))
        else:
            if not id_ or not spec:
                raise ValueError("bad --read entry: expected id=X :: path")
            items.append(("read", id_, spec))
    return items


def _item_order(argv: list[str], spec: dict) -> list[tuple[str, str]]:
    """Extract item options in user order after parse_argv has validated them."""
    events = []
    i = 0
    while i < len(argv):
        flag = argv[i]
        if flag == '--':
            break
        cfg = spec.get(flag)
        if cfg and cfg.get('type') != 'flag':
            if flag in ('--input', '--cmd', '--read'):
                events.append((flag, argv[i + 1]))
            i += 2
        else:
            i += 1
    # parse_argv uses the last --input value when repeated.
    last_input = next((i for i in range(len(events) - 1, -1, -1)
                       if events[i][0] == '--input'), None)
    return [event for i, event in enumerate(events)
            if event[0] != '--input' or i == last_input]


def _run_parallel(items: list[tuple[str, str, str]],
                  cfg: dict) -> list[dict]:
    """Выполнить items конкурентно, вернуть результаты в исходном порядке.

    Каждый item запускается в отдельном потоке (subprocess I/O-bound → потоки
    эффективны). Порядок результатов = порядок items.
    """
    def _one(item: tuple[str, str, str]) -> dict:
        kind, id_, spec = item
        try:
            if kind == "cmd":
                return _run_cmd(id_, spec, cfg)
            return _run_read(id_, spec, cfg)
        except Exception as exc:
            return _item_error_row(id_, spec, exc)

    workers = min(len(items), cfg.get("parallel_workers", 8) or 8)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_one, items))


def _symbols_cmd(path: str, stats: dict | None = None) -> int:
    """--symbols FILE: оглавление символов (C6.4, детерминированные regex)."""
    from . import symbols as sym
    rows, meta = sym.scan(path)
    if rows is None:
        return cli_mod.fail(
            f"cannot read {path}",
            hint="file missing or not readable",
            tool="exec",
        )
    rc = cli_mod.emit_jsonl(rows, meta, 500000, stats=stats)
    return 0 if not rows else rc


def _expand_id(id_: str, view: bool = False, raw_bytes: bool = False,
               group: int | None = None, stats: dict | None = None) -> int:
    """Read one ID under the same advisory lock as its cooperating writers."""
    if raw_bytes and not hasattr(sys.stdout, "buffer"):
        return cli_mod.fail("binary stdout is unavailable", tool="exec")
    try:
        fd = store.acquire_id_lock(id_)
    except OSError as exc:
        return cli_mod.fail(f"cannot lock id={id_}: {exc}", tool="exec")
    if fd is None:
        return cli_mod.fail(f"id is already in use: {id_}", tool="exec")
    try:
        if group is not None:
            return _expand_group_locked(id_, group, stats)
        return _expand_id_locked(id_, view, raw_bytes, stats)
    finally:
        store.release_id_lock(fd)


def _expand_group_locked(id_: str, group: int,
                         stats: dict | None = None) -> int:
    """Развернуть узел treegroup: байтовый диапазон проверенного источника."""
    d = store.day_dir()
    safe = store.storage_id(id_)
    index_path = d / f"{safe}.groups"
    if not index_path.is_file():
        return cli_mod.fail(
            f"no node index for id={id_}",
            hint="treegroup rows publish <id>.groups; duplicates have none",
            tool="exec",
        )
    try:
        node = None
        for line in index_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            candidate = json.loads(line)
            if candidate.get("i") == group:
                node = candidate
                break
        if node is None:
            raise ValueError("node not found")
        source = node["source"]
        if source.get("channel") != "stdout":
            raise ValueError("unsupported channel")
        raw = (d / f"{safe}.{source['channel']}").read_bytes()
        if hashlib.sha256(raw).hexdigest() != source.get("sha256"):
            raise ValueError("source changed")
        start, end = node["range"]
        if (not isinstance(start, int) or not isinstance(end, int)
                or isinstance(start, bool) or isinstance(end, bool)
                or start < 0 or end < start or end > len(raw)):
            raise ValueError("bad range")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return cli_mod.fail(
            f"cannot expand group {group} for id={id_}: {exc}",
            hint="node index/source changed; rerun option: batch",
            tool="exec",
        )
    # _expand_id already rejected a stdout without a binary buffer.
    sys.stdout.flush()
    sys.stdout.buffer.write(raw[start:end])
    sys.stdout.buffer.flush()
    if stats is not None:
        stats["bytes_emitted"] = end - start
        stats["channel"] = "groups"
    return 0


def _expand_id_locked(id_: str, view: bool, raw_bytes: bool,
                      stats: dict | None = None) -> int:
    """Развернуть полный канал, либо view; проверять hash dedup-ссылки."""
    def emit(raw: bytes, channel: str) -> None:
        if raw_bytes:
            sys.stdout.flush()
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
        else:
            sys.stdout.write(raw.decode("utf-8", errors="replace"))
        if stats is not None:
            stats["bytes_emitted"] = len(raw)
            stats["channel"] = channel

    d = store.day_dir()
    safe = store.storage_id(id_)
    refpath = d / f"{safe}.ref"
    if refpath.is_file():
        try:
            ref = json.loads(refpath.read_text(encoding="utf-8"))
            channel = ref["channel"]
            if channel not in ("stdout", "read") or not isinstance(ref["id"], str):
                raise ValueError("invalid reference")
            if ref.get("version") == 2:
                original = store.object_path(ref["sha256"])
                raw = original.read_bytes()
                if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
                    raise ValueError("corrupt snapshot")
                if view:
                    view_sha = ref.get("view_sha256")
                    if view_sha is None:
                        raise ValueError("no view snapshot")
                    raw = store.object_path(view_sha).read_bytes()
                    if hashlib.sha256(raw).hexdigest() != view_sha:
                        raise ValueError("corrupt view snapshot")
                emit(raw, "view" if view else channel)
                return 0
            # Legacy refs fingerprint only the body, not the view. A matching
            # body cannot authenticate a view that may have been overwritten.
            if view:
                raise ValueError("legacy view has no verified snapshot")
            source_fd = store.acquire_id_lock(ref["id"])
            if source_fd is None:
                raise ValueError("source id is in use")
            try:
                original = d / f"{store.storage_id(ref['id'])}.{channel}"
                raw = original.read_bytes()
                if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
                    raise ValueError("stale reference")
                emit(raw, channel)
                return 0
            finally:
                store.release_id_lock(source_fd)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    else:
        for suffix in (("view",) if view else ("stdout", "read", "binary", "errors")):
            p = d / f"{safe}.{suffix}"
            if p.is_file():
                raw = p.read_bytes()
                if suffix in ("stdout", "read"):
                    from .plugins import _dedup
                    expected = None
                    for rec in reversed(_dedup._load()):
                        if rec.get("id") == id_ and rec.get("channel") == suffix:
                            expected = rec.get("sha")
                            break
                    if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
                        return cli_mod.fail(
                            f"spill sha256 mismatch for id={id_}",
                            hint="spill integrity: sha256 mismatch; rerun option: batch",
                            tool="exec")
                emit(raw, suffix)
                return 0
    return cli_mod.fail(
        f"no spill for id={id_}",
        hint=hints.error_hint("exec", "expand_missing", id=id_),
        tool="exec",
    )


def _read_text(path: str) -> str | None:
    """Прочитать файл или None при ошибке (общее для preview/full)."""
    try:
        with open(path, encoding="utf-8", errors="replace", newline="") as fh:
            return fh.read()
    except OSError:
        return None


def _inline_preview(row: dict, cfg: dict) -> dict | None:
    """--detail preview: head+tail по каждому каналу, stderr ≥ stderr_floor."""
    from .plugins import _generic
    if row.get("source_error"):
        return None
    plugin = (row.get("processing") or {}).get("plugin", "").split("->", 1)[0]
    plugins_config = cfg.get("plugins") or {}
    plugin_config = plugins_config.get(plugin, {}) if isinstance(plugins_config, dict) else {}
    plugin_config = plugin_config if isinstance(plugin_config, dict) else {}
    filter_active = (row.get("filter_expr") or row.get("filter") or cfg.get("_filter")
                     or cfg.get("filter") or plugin_config.get("filter"))
    view_p = (row.get("view") or {}).get("path")
    if view_p:
        view_text = _read_text(view_p)
        if view_text is None:
            return None
        cap = int(cfg.get("preview_head", 100)) + int(cfg.get("preview_tail", 50))
        if filter_active:
            # A truncation marker is not a matched source line. Keep it out
            # of the strict channel and communicate omission out-of-band.
            # Use the same LF boundaries as the strict filter. splitlines()
            # also splits Unicode separators inside a matched source line.
            lines = view_text.split("\n") if view_text else []
            if view_text.endswith("\n"):
                lines.pop()
            n = max(0, cap)
            head = (n + 1) // 2
            tail = n - head
            selected = lines if len(lines) <= n else lines[:head] + (lines[-tail:] if tail else [])
            return {"stdout": "\n".join(selected), "stderr": "",
                    "omitted_note": "Filtered preview may omit lines; full view: --expand ID --view"}
        err_p = (row.get("stderr") or {}).get("path")
        err_text = _read_text(err_p) if err_p else ""
        if err_text:
            floor = float(cfg.get("stderr_floor", 0.2))
            out_part, err_part = _generic.stderr_floor(view_text, err_text, floor, cap)
            return {"stdout": out_part, "stderr": err_part,
                    "omitted_note": "Full output: stdout.path / stderr.path / --expand"}
        note = ("stderr unavailable; full output: stderr.path" if err_p and err_text is None
                else "Full output: stdout.path / --expand")
        return {"stdout": _generic.preview_lines(view_text, cap), "stderr": "",
                "omitted_note": note}
    # A failed filter must not cause a preview of the unfiltered source.
    if filter_active:
        return None
    out_p = (row.get("stdout") or {}).get("path") or (row.get("read") or {}).get("path")
    err_p = (row.get("stderr") or {}).get("path")
    if not out_p:
        return None
    out_t = _read_text(out_p)
    if out_t is None:
        return None
    err_t = _read_text(err_p) if err_p else ""
    cap = int(cfg.get("preview_head", 100)) + int(cfg.get("preview_tail", 50))
    floor = float(cfg.get("stderr_floor", 0.2))
    out_part, err_part = _generic.stderr_floor(out_t, err_t, floor, cap)
    return {
        "stdout": out_part,
        "stderr": err_part,
        "omitted_note": "Full output: stdout.path / --expand",
    }


def main(argv: list[str]) -> int:
    spec = {
        "--input": {"type": "str", "default": ""},
        "--cmd": {"type": "str", "multi": True},
        "--read": {"type": "str", "multi": True},
        "--mode": {"type": "str", "default": "sequential"},
        "--timeout": {"type": "int", "default": None},
        "--require": {"type": "str", "multi": True},
        "--expect": {"type": "str", "multi": True},
        "--expect-re": {"type": "str", "multi": True},
        "--stop-on-error": {"type": "flag"},
        "--raw": {"type": "flag"},
        "--detail": {"type": "str", "default": "meta"},
        "--gain": {"type": "flag"},
        "--lossless": {"type": "flag"},
        "--expand": {"type": "str", "default": ""},
        "--group": {"type": "str", "default": ""},
        "--view": {"type": "flag"},
        "--bytes": {"type": "flag"},
        "--text": {"type": "flag"},
        "--filter": {"type": "str", "default": ""},
        "--since": {"type": "str", "default": ""},
        "--until": {"type": "str", "default": ""},
        "--attr": {"type": "str", "multi": True},
        "--symbols": {"type": "str", "default": ""},
        "--row": {"type": "str", "default": ""},
    }

    try:
        values, positional = cli_mod.parse_argv(argv, spec)
    except ValueError as e:
        msg = str(e)
        return cli_mod.fail(msg, hint=_flag_error_hint(msg), tool="exec")

    if positional == ["__help__"]:
        sys.stdout.write(USAGE)
        return 0

    detail = values["--detail"]
    if detail not in ("meta", "preview", "full"):
        return cli_mod.fail(
            f"bad --detail: {detail}",
            hint=hints.error_hint("exec", "bad_detail", value=detail)
            or "valid: --detail meta|preview|full",
            tool="exec",
        )

    row_mode = values["--row"]
    if row_mode not in ("", "compact", "full"):
        return cli_mod.fail(
            f"bad --row: {row_mode}",
            hint="valid: --row compact|full",
            tool="exec",
        )

    if values["--bytes"] and not values["--expand"]:
        return cli_mod.fail("--bytes requires --expand", tool="exec")
    if values["--text"] and not values["--expand"]:
        return cli_mod.fail("--text requires --expand", tool="exec")
    if values["--bytes"] and values["--text"]:
        return cli_mod.fail("cannot combine --bytes and --text", tool="exec")

    group_raw = values["--group"]
    group = None
    if group_raw:
        if not values["--expand"]:
            return cli_mod.fail("--group requires --expand", tool="exec")
        if values["--view"] or values["--bytes"] or values["--text"]:
            return cli_mod.fail(
                "--group cannot combine with --view/--bytes/--text",
                hint="multi-exec --expand ID --group N",
                tool="exec",
            )
        try:
            group = int(group_raw)
        except ValueError:
            return cli_mod.fail(f"bad --group: {group_raw}",
                                hint="node index: <id>.groups",
                                tool="exec")
        if group < 0:
            return cli_mod.fail(f"bad --group: {group_raw}",
                                hint="node index: <id>.groups",
                                tool="exec")

    if values["--symbols"]:
        if values["--cmd"] or values["--read"] or values["--input"] or values["--expand"]:
            return cli_mod.fail(
                "--symbols is standalone (no --cmd/--read/--input)",
                hint="multi-exec --symbols FILE",
                tool="exec",
            )
        from .plugins import _metrics as _mt
        _stats: dict = {}
        _rc = _symbols_cmd(values["--symbols"], stats=_stats)
        _mt.record_expand(values["--symbols"], "symbols",
                          int(_stats.get("bytes_emitted", 0) or 0),
                          cfg=_identity_cfg(), kind="symbols")
        return _rc

    if values["--expand"]:
        if values["--cmd"] or values["--read"] or values["--input"]:
            return cli_mod.fail(
                "--expand is standalone (no --cmd/--read/--input)",
                hint="standalone: --expand ID; prerequisite: batch execution",
                tool="exec",
            )
        from .plugins import _metrics as _mt
        _stats = {}
        # Expansion returns the exact saved bytes by default. --text is an
        # explicit opt-in to replacement decoding for text-only consumers.
        _rc = _expand_id(values["--expand"], view=values["--view"],
                         raw_bytes=not values["--text"], group=group,
                         stats=_stats)
        _mt.record_expand(values["--expand"],
                          str(_stats.get("channel", "unknown")),
                          int(_stats.get("bytes_emitted", 0) or 0),
                          view=values["--view"], cfg=_identity_cfg())
        return _rc

    if values["--view"]:
        return cli_mod.fail("--view requires --expand", hint="multi-exec --expand ID --view", tool="exec")

    cfg = config.load_settings()
    # Reject malformed filter configuration before executing any command. A
    # silent fallback here can accidentally expose an unfiltered view.
    overrides = cfg.get("plugins")
    if overrides is not None and not isinstance(overrides, dict):
        return cli_mod.fail("plugins must be an object", tool="exec")
    if cfg.get("filter") is not None and not isinstance(cfg["filter"], str):
        return cli_mod.fail("filter must be a string", tool="exec")
    raw_settings = cfg.get("raw")
    if raw_settings is not None and (
            not isinstance(raw_settings, dict)
            or not isinstance(raw_settings.get("plugins", False), bool)):
        return cli_mod.fail("raw must be an object with a boolean plugins key",
                            tool="exec")
    if "info_messages" in cfg and not isinstance(cfg["info_messages"], bool):
        return cli_mod.fail("info_messages must be a boolean", tool="exec")
    pt = cfg.get("passthrough")
    if pt is not None and (
            not isinstance(pt, dict)
            or not isinstance(pt.get("enabled", True), bool)
            or not isinstance(pt.get("keep_spill", True), bool)
            or not isinstance(pt.get("single_position_only", True), bool)
            or not isinstance(pt.get("ansi", True), bool)
            or not isinstance(pt.get("safe_list", True), bool)
            or not isinstance(pt.get("max_bytes", 1500), int)
            or isinstance(pt.get("max_bytes", 1500), bool)
            or int(pt.get("max_bytes", 1500)) < 0):
        return cli_mod.fail("passthrough must be an object with a boolean enabled "
                            "and a nonnegative integer max_bytes", tool="exec")
    tail_threshold = cfg.get("tail_lines_threshold", 3)
    if type(tail_threshold) is not int or tail_threshold < 0:
        return cli_mod.fail("tail_lines_threshold must be a nonnegative integer",
                            tool="exec")
    # план 19: токеновые лимиты и их устаревшие предшественники — только int ≥ 0.
    for key in ("truncate_line_tokens", "min_input_tokens",
                "truncate_line", "min_input_length"):
        value = cfg.get(key)
        if value is not None and (type(value) is not int or value < 0):
            return cli_mod.fail(f"{key} must be a nonnegative integer",
                                tool="exec")
    row_error = rowview.validate(cfg)
    if row_error:
        return cli_mod.fail(row_error, tool="exec")
    if row_mode:
        cfg["_row"] = row_mode
    for name, settings in (overrides or {}).items():
        if not isinstance(settings, dict):
            return cli_mod.fail(f"plugin settings for {name} must be an object", tool="exec")
        if settings.get("filter") is not None and not isinstance(settings["filter"], str):
            return cli_mod.fail(f"plugin filter for {name} must be a string", tool="exec")
    if values["--timeout"] is not None:
        cfg["timeout"] = values["--timeout"]
    timeout_value = cfg.get("timeout", 60)
    if type(timeout_value) is not int or timeout_value < 0:
        return cli_mod.fail("timeout must be a nonnegative integer", tool="exec")
    # C6.3 + план 19 T5: токен-бюджет режется по точному счёту токенов,
    # байтовый max_output остаётся внешним физическим cap'ом.
    mot = cfg.get("max_output_tokens", 0)
    if type(mot) is not int or mot < 0 or (0 < mot < 8):
        return cli_mod.fail("max_output_tokens must be 0 or an integer >= 8", tool="exec")
    if mot > 0:
        try:
            byte_cap = int(cfg.get("max_output", 500000))
        except (ValueError, TypeError):
            return cli_mod.fail("max_output must be a valid byte limit", tool="exec")
        if byte_cap < 29:
            return cli_mod.fail("effective output budget must be at least 29 bytes", tool="exec")
        cfg["max_output"] = byte_cap
    cfg["_raw"] = values["--raw"]
    cfg["_detail"] = detail
    if values["--lossless"]:
        cfg["lossless"] = True
    cfg["_filter"] = values["--filter"]
    cfg["_since"] = values["--since"]
    cfg["_until"] = values["--until"]
    attrs: dict = {}
    for a in values["--attr"]:
        if "=" not in a or not a.split("=", 1)[0].strip():
            return cli_mod.fail("--attr needs key=value", tool="exec")
        k, v = a.split("=", 1)
        k = k.strip()
        if k.startswith("treegroup.") and k in attrs:
            return cli_mod.fail(f"duplicate --attr {k}", tool="exec")
        attrs[k] = v
    cfg["_attrs"] = attrs
    date_values = {}
    for name in ("since", "until"):
        value = cfg["_" + name] or attrs.get(name, "")
        if value:
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError("expected YYYY-MM-DD")
                day = date.fromisoformat(value)
                date_values[name] = day
            except ValueError:
                return cli_mod.fail(f"{name} must be a valid YYYY-MM-DD date", tool="exec")
    if ("since" in date_values and "until" in date_values
            and date_values["since"] > date_values["until"]):
        return cli_mod.fail("since must not be after until", tool="exec")
    cfg["_date_epochs"] = {
        key: int(datetime.combine(day, datetime_time.min if key == "since"
                                  else datetime_time.max, timezone.utc).timestamp())
        for key, day in date_values.items()
    }

    if (not values["--input"] and not values["--cmd"]
            and not values["--read"]):
        return cli_mod.fail(
            "nothing to run: give --input, --cmd or --read",
            hint=hints.hint("exec", "hint_empty"),
            tool="exec",
        )

    mode = values["--mode"]
    if mode not in ("sequential", "parallel"):
        return cli_mod.fail(
            f"bad --mode: {mode}",
            hint=hints.error_hint("exec", "bad_mode", value=mode),
            tool="exec",
        )

    gates: dict = {}
    try:
        items = _load_items(values, _item_order(argv, spec), gates)
    except ValueError as e:
        return cli_mod.fail(
            str(e),
            hint=hints.error_hint("exec", "bad_input", error=str(e)),
            tool="exec",
        )
    # Ошибки CLI-флагов --require/--expect/--expect-re — это не «bad input»
    # (это про --input JSON): подсказка должна объяснять формат флага.
    try:
        _parse_gates(values, gates)
    except ValueError as e:
        return cli_mod.fail(
            str(e),
            hint=hints.error_hint("exec", "gate_format"),
            tool="exec",
        )

    # Validate every read before running any batch item, so malformed ranges
    # cannot silently use defaults after an earlier command has side effects.
    validated_reads = {}
    for kind, ident, read_spec in items:
        if kind == "read":
            try:
                validated_reads[ident] = _parse_read(read_spec, strict=True)
            except ValueError as exc:
                return cli_mod.fail(f"bad read for {ident}: {exc}", tool="exec")
    cfg["_validated_reads"] = validated_reads

    ids = [i for (_, i, _) in items]
    if len(ids) != len(set(ids)):
        return cli_mod.fail(
            "duplicate id in batch",
            hint=hints.error_hint("exec", "duplicate_id"),
            tool="exec",
        )
    if not items:
        return cli_mod.fail(
            "empty batch",
            hint=hints.error_hint("exec", "empty_batch"),
            tool="exec",
        )

    gate_error = _validate_gates(gates, items)
    if gate_error:
        return cli_mod.fail(gate_error,
                            hint=hints.error_hint("exec", "bad_gate", error=gate_error),
                            tool="exec")
    ordered_gates = bool(gates.get("require")) or values["--stop-on-error"]
    if ordered_gates and mode == "parallel":
        return cli_mod.fail(
            "--require/--stop-on-error need --mode sequential",
            hint=hints.error_hint("exec", "gate_parallel"),
            tool="exec",
        )
    require_map = gates.get("require") or {}
    expect_map = gates.get("expect") or {}

    if any(kind == "cmd" for kind, _, _ in items) and shutil.which("bash") is None:
        return cli_mod.fail("bash not found",
                            hint=hints.error_hint("exec", "dep_missing", dep="bash"),
                            tool="exec")

    if mode == "parallel":
        workers = cfg.get("parallel_workers", 8)
        if type(workers) is not int or workers < 1:
            return cli_mod.fail("parallel_workers must be a positive integer", tool="exec")
        for (k, id_, spec) in items:
            probe = spec if k == "cmd" else "cat"
            # The prefix allowlist alone also matches shell compound commands.
            # Reject shell syntax before executing anything in the batch. This
            # is a conservative check, not an OS sandbox for tool-specific flags.
            if not _parallel_safe(probe):
                return cli_mod.fail(
                    f"parallel denied for {id_}",
                    hint=hints.error_hint("exec", "parallel_denied", id=id_),
                    tool="exec",
                )

    if cfg["_date_epochs"]:
        from . import plugins
        for kind, ident, command in items:
            if kind == "cmd":
                pre = plugins.pre_rewrite(command, cfg)
                if pre["plugin"] != "git/log":
                    return cli_mod.fail(
                        f"date filter is unsupported for command {ident}",
                        hint="dates currently apply only to simple git log and --read",
                        tool="exec")
                if (cfg["_raw"] or "skipped_attr:date_conflict_or_unsafe" in pre["applied"]):
                    return cli_mod.fail(
                        f"date filter cannot be safely applied to git log for {ident}",
                        hint="supported: simple git log, no explicit date flags, no --raw",
                        tool="exec")

    try:
        store.cleanup(cfg.get("keep_days", 1))
    except Exception:
        pass
    try:
        store.cleanup_metrics(int((cfg.get("metrics") or {}).get("keep_days", 30)))
    except Exception:
        pass
    cfg["_batch_id"] = uuid.uuid4().hex
    cfg["_session"] = session_mod.detect()

    results: list[dict] = []
    if mode == "parallel" and len(items) > 1:
        results = _run_parallel(items, cfg)
        for r in results:
            _apply_expect(r, expect_map.get(r.get("id")))
    else:
        stop_on_error = values["--stop-on-error"]
        status_by_id: dict[str, str] = {}
        for (kind, id_, spec) in items:
            unmet = [dep for dep in require_map.get(id_, [])
                     if status_by_id.get(dep) != "ok"]
            if unmet:
                row = _skipped_row(id_, spec, unmet, "requirement")
            elif stop_on_error and any(s != "ok" for s in status_by_id.values()):
                row = _skipped_row(id_, spec, ["--stop-on-error"], "stop_on_error")
            else:
                try:
                    if kind == "cmd":
                        row = _run_cmd(id_, spec, cfg)
                    else:
                        row = _run_read(id_, spec, cfg)
                except Exception as exc:
                    row = _item_error_row(id_, spec, exc)
                _apply_expect(row, expect_map.get(id_))
            status_by_id[id_] = row.get("status", "error")
            results.append(row)

    # --detail: инлайн-превью / полный текст (formats §7)
    if detail == "preview":
        for r in results:
            pv = _inline_preview(r, cfg)
            if pv:
                r["preview"] = pv
    elif detail == "full":
        for r in results:
            if r.get("source_error"):
                r["full_error"] = "full text unavailable: source integrity not verified"
                continue
            for ch in ("stdout", "stderr", "read"):
                p = (r.get(ch) or {}).get("path")
                if p:
                    t = _read_text(p)
                    if t is not None:
                        r[f"{ch}_text"] = t

    def _row_failed(r: dict) -> bool:
        if r.get("status") != "ok":
            return True
        proc = r.get("processing") or {}
        return bool(r.get("filter_error") or r.get("source_error")
                    or r.get("sidecar_error")
                    or proc.get("state") in ("failed_fail_open", "empty_error")
                    or proc.get("verdict") == "failed")

    failed = sum(1 for r in results if _row_failed(r))
    timo = sum(1 for r in results if r.get("timeout"))
    total_ms = sum(r.get("ms", 0) for r in results)
    ok_count = len(results) - failed
    timeout = cfg.get("timeout", 60)

    # ошибки уровня обёртки → в журнал для доработки хелперов
    for r in results:
        if r.get("status") == "timeout":
            errlog.log("exec", "timeout", f"id {r['id']} timed out",
                       id=r["id"], cmd=r.get("cmd"), timeout=timeout)
        elif r.get("status") == "error" and r.get("error"):
            errlog.log("exec", "read_error", r.get("error", ""),
                       id=r["id"], spec=r.get("cmd"))

    if failed == 0:
        hint = hints.hint("exec", "hint_success",
                          ok=ok_count, total=len(results))
    elif timo == failed:
        # все падения — таймауты → совет удвоить таймаут
        first = next((r for r in results if r.get("timeout")), results[0])
        hint = hints.hint("exec", "hint_timeout",
                          id=first["id"], timeout=timeout,
                          double=timeout * 2)
    elif failed == len(results):
        hint = hints.hint("exec", "hint_all_failed",
                          failed=failed, total=len(results))
    else:
        hint = hints.hint("exec", "hint_partial",
                          ok=ok_count, failed=failed, total=len(results))
    if failed:
        # Подсказка про чтение файлов нужна только когда есть что читать.
        tip = hints.info_hint("view_file")
        if tip:
            hint = f"{hint} {tip}"

    from .plugins import _metrics as _mt

    meta = {
        "total": len(results),
        "failed": failed,
        "timeout": timo,
        "ms": total_ms,
        "hint": hint,
        "plugins": _mt.aggregate(results),
    }
    skipped_count = sum(1 for r in results if r.get("status") == "skipped")
    if skipped_count:
        meta["skipped"] = skipped_count
    if values["--raw"]:
        meta["raw_bypass"] = True
        meta["raw_tokens"] = sum(
            _mt.tokens_est(int((r.get("stdout") or {}).get("bytes", 0)))
            + _mt.tokens_est(int((r.get("stderr") or {}).get("bytes", 0)))
            for r in results
        )
    if values["--gain"]:
        meta["gain"] = _mt.gain(results, cfg)
    meta["schema"] = rowview.schema_version(cfg)
    # Метрики и integrity-проверки уже посчитаны по полным rows; в вывод
    # уходит сокращённая проекция (служебные поля скрыты по умолчанию).
    _apply_passthrough(results, cfg, values)
    published = ([rowview.project_row(r, cfg) for r in results]
                 if rowview.compact_enabled(cfg)
                 else [rowview.order_row(r) for r in results])
    if values["--gain"]:
        meta["gain"].update(_mt.emitted_gain(results, published))
    if failed == 0 and any(_needs_output_path(r) for r in published):
        tip = hints.info_hint("view_file")
        if tip:
            hint = f"{hint} {tip}".strip()
            meta["hint"] = hint
    meta = rowview.project_meta(meta, cfg)
    meta_bytes = len(json.dumps(meta, ensure_ascii=False))
    keep_defaults = not rowview.compact_enabled(cfg)
    publish_stats: dict = {}
    if mot:
        rc = cli_mod.emit_budget_jsonl(published, meta, cfg["max_output"],
                                       keep_defaults=keep_defaults,
                                       stats=publish_stats,
                                       max_tokens=mot)
    else:
        rc = cli_mod.emit_jsonl(
            published, meta, cfg.get("max_output", 500000),
            keep_defaults=keep_defaults, stats=publish_stats,
        )
    # Метрики пишутся после публикации: emitted — это фактически записанные
    # байты, а не размер строк до обрезки по max_output/max_output_tokens.
    _mt.append_emit_metrics(
        results, published, meta_bytes, cfg=cfg,
        emitted_bytes=int(publish_stats.get("bytes_emitted", 0) or 0),
        output_truncated=bool(publish_stats.get("truncated")),
    )
    return rc


def main_entry():
    """Точка входа для console_scripts."""
    sys.exit(main(sys.argv[1:]))


def _flag_error_hint(msg: str) -> str:
    """Подсказка для ошибок парсера флагов."""
    import re
    m = re.search(r'unknown flag: (\S+)', msg)
    if m:
        return hints.error_hint("exec", "unknown_flag", flag=m.group(1))
    m = re.search(r'missing value for (\S+)', msg)
    if m:
        return hints.error_hint("exec", "missing_value", flag=m.group(1))
    m = re.search(r'bad int for (\S+): (\S+)', msg)
    if m:
        return hints.error_hint("exec", "bad_int",
                                flag=m.group(1), value=m.group(2))
    return ""


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
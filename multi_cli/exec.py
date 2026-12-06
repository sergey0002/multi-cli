"""exec.py — пакетный запуск N команд и чтений с spill-выводом.

Entry point: python3 -m multi_cli.exec
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import cli as cli_mod
from . import config
from . import errlog
from . import hints
from . import store


PARALLEL_ALLOW = re.compile(
    r'^(rg|grep|git (log|diff|show|blame|status)|php -l|php -m|php --version'
    r'|ls|cat|head|tail|wc|file|stat'
    r'|python3 .doc/jsondoc_scripts/jsondoc\.py (get|batch))([ \t]|$)'
)

USAGE = """\
Usage: multi-exec [--input FILE] [--cmd "id=X :: command"]...
  [--read "id=X :: path [+offset] [limit]"]...
  [--mode sequential|parallel] [--timeout SEC]
Exit: 0 все ok, 1 хотя бы одна упала (JSON полный), 2 ошибка батча.

Настройки вывода (tail_lines_error, tail_lines_ok, keep_days, truncate_line,
timeout, max_output) — в multi-cli.json или MULTI_CLI_CONFIG.
"""


def _parse_entry(s: str) -> tuple[str | None, str | None]:
    m = re.match(r'\s*id\s*=\s*([^:]+?)\s*::\s*(.*)$', s or '', re.S)
    if not m:
        return None, None
    return m.group(1).strip(), m.group(2).strip()


def _parse_read(spec: str) -> tuple[str, int, int]:
    """path [+offset] [limit]. offset с плюсом как в плане."""
    parts = spec.strip().split()
    if not parts:
        return "", 1, 100
    path = parts[0]
    off = 1
    lim = 100
    rest = parts[1:]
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
    return path, max(1, off), max(1, lim)


def _detect_status(exit_code: int, timed_out: bool) -> str:
    if timed_out:
        return "timeout"
    if exit_code == 0:
        return "ok"
    return "error"


def _run_cmd(id_: str, cmd: str, cfg: dict) -> dict:
    """Выполнить команду, spill вывода, вернуть row с cmd-полем."""
    t0 = time.time()
    timeout = cfg.get("timeout", 60)
    truncate_line = cfg.get("truncate_line", 300)
    tail_err = cfg.get("tail_lines_error", 5)
    tail_ok = cfg.get("tail_lines_ok", 0)
    timed_out = False
    try:
        p = subprocess.run(
            ["timeout", str(timeout), "bash", "-c", cmd],
            capture_output=True, text=True, errors="replace",
        )
        exit_code = p.returncode
        out = p.stdout.replace('\x00', '[NUL]')
        err = p.stderr.replace('\x00', '[NUL]')
        timed_out = (exit_code == 124)
    except Exception as e:
        exit_code = 1
        out = ""
        err = str(e)
    ms = int((time.time() - t0) * 1000)

    status = _detect_status(exit_code, timed_out)

    stdout_meta = store.spill(id_, "stdout", out)
    stderr_meta = store.spill(id_, "stderr", err)

    row = {
        "id": id_,
        "cmd": cmd,
        "status": status,
        "exit": exit_code,
        "ms": ms,
        "stdout": stdout_meta,
        "stderr": stderr_meta,
        "timeout": timed_out,
    }

    if status in ("error", "timeout") and err.strip():
        stderr_meta["tail"] = cli_mod.tail_lines(err, tail_err, truncate_line)
    if status == "ok" and tail_ok > 0 and out.strip():
        stdout_meta["tail"] = cli_mod.tail_lines(out, tail_ok, truncate_line)

    return row


def _run_read(id_: str, spec: str, cfg: dict) -> dict:
    """Прочитать файл со срезом, spill, вернуть row."""
    t0 = time.time()
    path, off, lim = _parse_read(spec)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return {
            "id": id_,
            "cmd": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "file": path,
            "error": "not found",
        }
    except Exception as e:
        return {
            "id": id_,
            "cmd": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "file": path,
            "error": str(e),
        }

    text = raw.decode("utf-8", errors="replace")
    all_lines = text.splitlines()
    total = len(all_lines)
    if off > total and total > 0:
        return {
            "id": id_,
            "cmd": spec,
            "status": "error",
            "exit": 1,
            "ms": 0,
            "file": path,
            "error": "offset beyond EOF",
            "total_lines": total,
        }

    sl = all_lines[off - 1: off - 1 + lim]
    slice_text = "\n".join(sl)
    if sl and text.endswith("\n"):
        slice_text += "\n"
    ms = int((time.time() - t0) * 1000)

    read_meta = store.spill(id_, "read", slice_text)
    eof = (off - 1 + lim) >= total

    row = {
        "id": id_,
        "cmd": spec,
        "status": "ok",
        "exit": 0,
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

    return row


def _load_items(values: dict) -> list[tuple[str, str, str]]:
    """Собрать items: (kind, id, spec)."""
    items: list[tuple[str, str, str]] = []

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
            id_ = str(el["id"])
            if "cmd" in el:
                items.append(("cmd", id_, str(el["cmd"])))
            elif "file" in el:
                off = el.get("offset", 1)
                lim = el.get("limit", 100)
                items.append(
                    ("read", id_, f"{el['file']} +{off} {lim}")
                )
            else:
                raise ValueError(f"item {id_} needs cmd or file")

    for s in values["--cmd"]:
        id_, spec = _parse_entry(s)
        if id_:
            items.append(("cmd", id_, spec))

    for s in values["--read"]:
        id_, spec = _parse_entry(s)
        if id_:
            items.append(("read", id_, spec))

    return items


def _run_parallel(items: list[tuple[str, str, str]],
                  cfg: dict) -> list[dict]:
    """Выполнить items конкурентно, вернуть результаты в исходном порядке.

    Каждый item запускается в отдельном потоке (subprocess I/O-bound → потоки
    эффективны). Порядок результатов = порядок items.
    """
    def _one(item: tuple[str, str, str]) -> dict:
        kind, id_, spec = item
        if kind == "cmd":
            return _run_cmd(id_, spec, cfg)
        return _run_read(id_, spec, cfg)

    workers = min(len(items), cfg.get("parallel_workers", 8) or 8)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_one, items))


def main(argv: list[str]) -> int:
    spec = {
        "--input": {"type": "str", "default": ""},
        "--cmd": {"type": "str", "multi": True},
        "--read": {"type": "str", "multi": True},
        "--mode": {"type": "str", "default": "sequential"},
        "--timeout": {"type": "int", "default": None},
    }

    try:
        values, positional = cli_mod.parse_argv(argv, spec)
    except ValueError as e:
        msg = str(e)
        return cli_mod.fail(msg, hint=_flag_error_hint(msg), tool="exec")

    if positional == ["__help__"]:
        sys.stderr.write(USAGE)
        return 2

    cfg = config.load_config()
    if values["--timeout"] is not None:
        cfg["timeout"] = values["--timeout"]

    try:
        store.cleanup(cfg.get("keep_days", 1))
    except Exception:
        pass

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

    for dep in ("timeout", "python3"):
        if shutil.which(dep) is None:
            return cli_mod.fail(
                f"{dep} not found",
                hint=hints.error_hint("exec", "dep_missing", dep=dep),
                tool="exec",
            )

    try:
        items = _load_items(values)
    except ValueError as e:
        return cli_mod.fail(
            str(e),
            hint=hints.error_hint("exec", "bad_input", error=str(e)),
            tool="exec",
        )

    items = [(k, i, s) for (k, i, s) in items if i]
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

    if mode == "parallel":
        for (k, id_, spec) in items:
            probe = spec if k == "cmd" else "cat"
            if not PARALLEL_ALLOW.match(probe.strip()):
                return cli_mod.fail(
                    f"parallel denied for {id_}",
                    hint=hints.error_hint("exec", "parallel_denied", id=id_),
                    tool="exec",
                )

    results: list[dict] = []
    if mode == "parallel" and len(items) > 1:
        results = _run_parallel(items, cfg)
    else:
        for (kind, id_, spec) in items:
            if kind == "cmd":
                r = _run_cmd(id_, spec, cfg)
            else:
                r = _run_read(id_, spec, cfg)
            results.append(r)

    failed = sum(1 for r in results if r.get("status") != "ok")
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
        tip = hints.info_hint("view_file")
        if tip:
            hint = f"{hint} {tip}"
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

    meta = {
        "total": len(results),
        "failed": failed,
        "timeout": timo,
        "ms": total_ms,
        "hint": hint,
    }
    return cli_mod.emit_jsonl(
        results, meta, cfg.get("max_output", 500000)
    )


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
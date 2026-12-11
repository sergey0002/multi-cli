"""metrics.py — multi-metrics: отчёт по экономии контекста из файлов метрик.

Читает <root>/_metrics/*.jsonl (и легаси <day>/_metrics.jsonl), фильтрует и
печатает сводку. Ничего не запускает и не пишет в spill.

Токены: байты // 4, деление один раз в конце агрегации.
`tokens_cached` — spill-дедуп (dup_of), а не кэш промптов модели.
"""
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

from . import cli as cli_mod
from . import session as session_mod
from . import store
from .plugins import _metrics

USAGE = """\
Usage: multi-metrics [--day YYYY-MM-DD] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  [--session last|current|<id>|all] [--session-key run|pid|all]
  [--source exec|search|hook|bench|expand|all]
  [--batch ID] [--id ID] [--plugin P] [--state S] [--agent A]
  [--by source|plugin|state|batch|session|agent|none]
  [--detail meta|summary|batches|rows] [--top N] [--output FILE]
Exit: 0 records present, 1 no records, 2 argument error.
"""

SOURCE_KINDS = {
    "exec": ("row", "batch", "emit"),
    "search": ("search",),
    "hook": ("hook",),
    "bench": ("bench",),
    "expand": ("expand", "symbols"),
}
DETAILS = ("meta", "summary", "batches", "rows")
GROUP_KEYS = ("source", "plugin", "state", "batch", "session", "agent", "none")


def _parse_day(value: str, flag: str) -> datetime.date | None:
    try:
        if len(value) != 10:
            raise ValueError
        return datetime.date.fromisoformat(value)
    except ValueError:
        cli_mod.fail(f"bad {flag}: {value}",
                     hint="format: YYYY-MM-DD", tool="metrics")
        return None


def _days(values: dict) -> list[str] | None:
    if values["--day"]:
        day = _parse_day(values["--day"], "--day")
        return [day.isoformat()] if day else []
    since = values["--since"]
    until = values["--until"]
    if not since and not until:
        return None
    start = _parse_day(since, "--since") if since else None
    end = _parse_day(until, "--until") if until else None
    if (since and start is None) or (until and end is None):
        return []
    if start and end and start > end:
        cli_mod.fail("--since must not be after --until", tool="metrics")
        return []
    start = start or end
    end = end or start
    days = []
    cursor = start
    while cursor <= end and len(days) < 366:
        days.append(cursor.isoformat())
        cursor += datetime.timedelta(days=1)
    return days


def _matches_session(rec: dict, wanted: str, key: str, current: dict | None) -> bool:
    session = rec.get("session")
    if wanted == "all":
        return True
    if wanted == "current":
        current = current or {}
        if key in ("run", "all") and session == current.get("session"):
            return True
        if key in ("pid", "all"):
            return rec.get("agent_pid") == current.get("agent_pid")
        return False
    if wanted == "last":
        return session == _LAST_SESSION.get("value")
    return isinstance(session, str) and wanted in session


_LAST_SESSION: dict = {"value": None}


def _last_session(records: list[dict]) -> str | None:
    best = None
    best_ts = ""
    for rec in records:
        session = rec.get("session")
        ts = rec.get("ts")
        if not isinstance(session, str) or not isinstance(ts, str):
            continue
        if ts >= best_ts:
            best_ts = ts
            best = session
    return best


def _filter(records: list[dict], values: dict, current: dict | None) -> list[dict]:
    source = values["--source"]
    kinds = (SOURCE_KINDS.get(source) if source != "all" else None)
    out = []
    for rec in records:
        kind = rec.get("kind", "row")
        if kinds is not None and kind not in kinds:
            continue
        if not _matches_session(rec, values["--session"], values["--session-key"],
                                current):
            continue
        if values["--batch"] and rec.get("batch_id") != values["--batch"]:
            continue
        if values["--id"] and rec.get("id") != values["--id"]:
            continue
        if values["--plugin"] and rec.get("plugin") != values["--plugin"]:
            continue
        if values["--state"] and rec.get("state") != values["--state"]:
            continue
        if values["--agent"] and rec.get("agent") != values["--agent"]:
            continue
        out.append(rec)
    return out


def _publish_file(path: str, payload: dict) -> dict | None:
    target = Path(os.path.abspath(path))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        store._atomic_write(target, raw)
        os.chmod(target, 0o600)
    except OSError as exc:
        cli_mod.fail(f"cannot write {path}: {exc}", tool="metrics")
        return None
    return {"path": str(target), "bytes": len(raw),
            "lines": raw.count(b"\n") + (0 if not raw or raw.endswith(b"\n") else 1),
            "sha256": hashlib.sha256(raw).hexdigest()}


def main(argv: list[str]) -> int:
    spec = {
        "--day": {"type": "str", "default": ""},
        "--since": {"type": "str", "default": ""},
        "--until": {"type": "str", "default": ""},
        "--session": {"type": "str", "default": "last"},
        "--session-key": {"type": "str", "default": "all"},
        "--source": {"type": "str", "default": "all"},
        "--batch": {"type": "str", "default": ""},
        "--id": {"type": "str", "default": ""},
        "--plugin": {"type": "str", "default": ""},
        "--state": {"type": "str", "default": ""},
        "--agent": {"type": "str", "default": ""},
        "--by": {"type": "str", "default": "none"},
        "--detail": {"type": "str", "default": "meta"},
        "--top": {"type": "int", "default": 20},
        "--output": {"type": "str", "default": ""},
    }
    try:
        values, positional = cli_mod.parse_argv(argv, spec)
    except ValueError as exc:
        msg = str(exc)
        return cli_mod.fail(msg, hint="multi-metrics --help", tool="metrics")

    if positional == ["__help__"]:
        sys.stdout.write(USAGE)
        return 0
    if values["--session-key"] not in ("run", "pid", "all"):
        return cli_mod.fail(f"bad --session-key: {values['--session-key']}",
                            hint="valid: run|pid|all", tool="metrics")
    if values["--source"] not in tuple(SOURCE_KINDS) + ("all",):
        return cli_mod.fail(f"bad --source: {values['--source']}",
                            hint="valid: exec|search|hook|bench|expand|all",
                            tool="metrics")
    if values["--by"] not in GROUP_KEYS:
        return cli_mod.fail(f"bad --by: {values['--by']}",
                            hint="valid: " + "|".join(GROUP_KEYS), tool="metrics")
    if values["--detail"] not in DETAILS:
        return cli_mod.fail(f"bad --detail: {values['--detail']}",
                            hint="valid: " + "|".join(DETAILS), tool="metrics")
    if values["--top"] < 0:
        return cli_mod.fail("--top must be nonnegative", tool="metrics")

    days = _days(values)
    if days == []:
        return 2

    records, stats = _metrics.read_records(days)
    if values["--session"] == "last":
        _LAST_SESSION["value"] = _last_session(records)
    current = session_mod.detect() if values["--session"] == "current" else None
    selected = _filter(records, values, current)
    if not selected:
        sys.stdout.write(json.dumps(
            {"_meta": {"records": 0, "hint": "no metric records for filters"}},
            ensure_ascii=False) + "\n")
        return 1

    summary = _metrics.summarize(selected, stats)
    meta: dict = {
        "filters": {key: values[key] for key in
                    ("--day", "--since", "--until", "--session", "--session-key",
                     "--source", "--batch", "--id", "--plugin", "--state",
                     "--agent", "--by", "--detail", "--top")},
        "days": days,
        "scope": "exec+search+hook+bench+expand",
        "hint": f"records: {len(selected)}; summary: payload.summary; filters: meta.filters",
    }
    payload: dict = {"summary": summary}
    if values["--by"] != "none":
        payload["by"] = _metrics.group_by(selected, values["--by"])
    if values["--detail"] in ("batches", "rows"):
        kind = "batch" if values["--detail"] == "batches" else "row"
        items = [r for r in selected if r.get("kind", "row") == kind]
        payload["items"] = items[:values["--top"]]
        meta["items_total"] = len(items)
        meta["items_shown"] = len(payload["items"])
    if values["--output"]:
        published = _publish_file(values["--output"],
                                  {"summary": summary, "records": selected})
        if published is None:
            return 2
        meta["output_file"] = published
    meta.update(summary)
    sys.stdout.write(json.dumps({**payload, "_meta": meta}, ensure_ascii=False) + "\n")
    return 0


def main_entry():
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":  # pragma: no cover
    main_entry()

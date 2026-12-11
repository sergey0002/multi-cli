#!/usr/bin/env python3
"""kilo_history_stats.py — статистика команд из истории сессий Kilo Code.

Читает ``kilo.db`` (SQLite, строго read-only) одним проходом и агрегирует
**все** вызовы инструментов с командой (не только multi-cli): любой bash/shell
вызов агента попадает в статистику. По всем сессиям считает:

* уникальные команды и их повторы;
* уникальные наборы атрибутов (флаги + ``--attr key=value``);
* размеры вывода (символы, байты, оценка токенов ``bytes // 4``);
* долю ошибок и пустых выводов.

Шум отфильтровывается: патчи, heredoc, inline-код и атрибуты-«пустышки»
(значения-хеши/пути/длинные тексты) не попадают в наборы атрибутов —
они не несут ценности для выбора плагинов.

Результат — таблица для выбора плагинов: какие семейства команд реально
запускают агенты и где сосредоточены токены вывода. Схема БД и рецепты
запросов — ``doc/kilo-code-logs.md``; бенчмарк — ``benchmark/15-benchmark-report.md``.

Запуск::

    python3 scripts/kilo_history_stats.py
    python3 scripts/kilo_history_stats.py --project multicall --since 2026-12-01
    python3 scripts/kilo_history_stats.py --top 40 --json out.json --md out.md

Только стандартная библиотека. В анализируемую БД ничего не пишется.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import shlex
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = "~/.local/share/kilo/kilo.db"

#: Версия схемы JSON-отчёта (F2). Потребители проверяют совместимость.
SCHEMA_VERSION = 1

#: Стабильная схема отчёта (F2): обязательные поля и типы. Добавление новых
#: необязательных полей не меняет версию; удаление/переименование — мажорная.
JSON_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "multi-cli/kilo-history-stats.json",
    "title": "Kilo history stats",
    "type": "object",
    "required": ["schema_version", "meta", "totals", "families", "commands"],
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "meta": {"type": "object", "required": ["db", "window", "project"]},
        "totals": {
            "type": "object",
            "required": ["calls", "errors", "empty", "chars", "bytes", "tokens"],
            "properties": {
                "calls": {"type": "integer", "minimum": 0},
                "errors": {"type": "integer", "minimum": 0},
                "empty": {"type": "integer", "minimum": 0},
                "chars": {"type": "integer", "minimum": 0},
                "bytes": {"type": "integer", "minimum": 0},
                "tokens": {"type": "integer", "minimum": 0},
            },
        },
        "families": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["family", "calls", "tokens", "errors", "empty"],
                "properties": {
                    "family": {"type": "string"},
                    "calls": {"type": "integer", "minimum": 0},
                    "tokens": {"type": "integer", "minimum": 0},
                    "errors": {"type": "integer", "minimum": 0},
                    "empty": {"type": "integer", "minimum": 0},
                },
            },
        },
        "commands": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["command", "calls", "tokens", "family"],
                "properties": {
                    "command": {"type": "string"},
                    "calls": {"type": "integer", "minimum": 0},
                    "tokens": {"type": "integer", "minimum": 0},
                    "family": {"type": "string"},
                },
            },
        },
    },
}

#: Секреты, которые маскируются по умолчанию (F1). Значение не сохраняется.
SECRET_PATTERNS = (
    # Authorization: Bearer|token|Basic <value> — частая форма заголовка.
    (re.compile(r"(?i)\b(authorization\s*:\s*(?:bearer|token|basic)\s+)([^\s\"']+)"),
     r"\1<REDACTED>"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 <REDACTED>"),
    # Токены известных провайдеров по префиксу (sgp_/ghp_/sk-/xoxb-/AKIA...).
    (re.compile(r"\b(?:sgp|sgs)_[A-Za-z0-9_]{10,}"
                r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
                r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
                r"|\bsk-[A-Za-z0-9_-]{16,}"
                r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
                r"|\bAKIA[0-9A-Z]{16}"
                r"|\b(?:glpat|npm)_[A-Za-z0-9_-]{16,}"),
     "<REDACTED>"),
    (re.compile(r"(?i)\b(token|api[_-]?key|apikey|password|passwd|secret)"
                r"\s*[:=]\s*([^\s,;\"']+)"),
     r"\1=<REDACTED>"),
    (re.compile(r"(?i)(--(?:token|api-key|apikey|password|secret|auth))\s+([^\s]+)"),
     r"\1 <REDACTED>"),
)

#: Обёртки, которые не меняют смысл команды (снимаются перед определением семьи).
WRAPPERS = {"sudo", "doas", "nohup", "time", "nice", "env", "command", "exec"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
PYTHONS = {"python", "python3", "python3.10", "python3.11", "python3.12", "python3.13"}
NODE_RUNNERS = {"npx", "npm", "pnpm", "yarn", "bunx", "bun", "node"}
SUBCMD_RE = re.compile(r"^[a-z][a-z0-9:_-]*$")
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
ATTR_RE = re.compile(r"^--attr$")

#: Ключи `--attr`, значения которых — полезная нагрузка, а не семантика вызова.
NOISE_ATTR_KEYS = {
    "patch", "diff", "content", "body", "text", "data", "value", "code",
    "script", "cmd", "command", "sql", "query", "json", "payload", "input",
    "output", "file", "path", "url", "msg", "message",
}
#: Флаги, которые не меняют ответ команды (только оформление вывода).
NOISE_FLAGS = {"--color", "--no-color", "--ansi", "--no-ansi",
               "--progress", "--no-progress"}
#: Маркеры команд, бесполезных для выбора плагинов (патчи, inline-код, правки).
NOISE_COMMAND_MARKERS = (
    "git apply", "patch -p", "sed -i", "perl -", "awk ", "base64",
    "python -c", "python3 -c", "import subprocess", "exec(", "<<",
)
HASH_RE = re.compile(r"^[0-9a-fA-F]{16,}$")


def is_noise_command(command: str) -> bool:
    """Патч/heredoc/inline-код — не команда, а полезная нагрузка."""
    low = command.lower()
    if any(marker in low for marker in NOISE_COMMAND_MARKERS):
        return True
    return len(command) > 400


def _noisy_value(value: str) -> bool:
    """Значение атрибута — хеш/путь/URL/длинный текст: семантики не несёт."""
    if not value or len(value) > 80 or "\n" in value:
        return True
    if HASH_RE.match(value) or value.startswith(("/", "~", "./")) or "://" in value:
        return True
    return False


def open_db(path: str) -> sqlite3.Connection:
    """Открывает kilo.db только на чтение; не создаёт файл."""
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"kilo.db не найден: {p}\nукажите путь через --db")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def day_ms(value: str | None, end: bool = False) -> int | None:
    """'YYYY-MM-DD' → epoch мс (UTC); end=True — начало следующего дня."""
    if not value:
        return None
    try:
        d = dt.datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
    except ValueError as exc:
        raise SystemExit(f"неверная дата {value!r}: ожидался YYYY-MM-DD") from exc
    if end:
        d += dt.timedelta(days=1)
    return int(d.timestamp() * 1000)


def argv_of(command: str) -> list[str]:
    """Токенизирует команду; при ошибке shlex — простое разбиение."""
    try:
        return shlex.split(command.replace("\n", " "), posix=True)
    except ValueError:
        return command.split()


def _unwrap(argv: list[str], depth: int = 0) -> list[str]:
    """Снимает env-присваивания и обёртки; раскрывает `bash -c '...'`."""
    if depth > 3:
        return argv
    i = 0
    while i < len(argv) and (ENV_RE.match(argv[i]) or argv[i] in WRAPPERS):
        i += 1
    argv = argv[i:]
    if not argv:
        return []
    exe = Path(argv[0]).name
    if exe in SHELLS and len(argv) > 2 and argv[1] in {"-c", "-lc", "-ic"}:
        return _unwrap(argv_of(argv[2]), depth + 1)
    return argv


def family_of(command: str) -> str:
    """Семейство команд: `git status`, `pytest`, `python -m pytest`, ..."""
    argv = _unwrap(argv_of(command))
    if not argv:
        return "<empty>"
    exe = Path(argv[0]).name
    rest = argv[1:]

    if exe in SHELLS:
        if rest and not rest[0].startswith("-"):
            script = Path(rest[0]).name
            if script.endswith((".sh", ".bash")) or "/" in rest[0]:
                return script
        return exe
    if exe in PYTHONS:
        if "-m" in rest[:2]:
            i = rest.index("-m")
            if i + 1 < len(rest):
                return f"{exe} -m {rest[i + 1]}"
        if rest and rest[0].endswith(".py"):
            return f"{exe} {Path(rest[0]).name}"
        return exe
    if exe in NODE_RUNNERS and rest:
        return f"{exe} {rest[0]}"
    if rest and SUBCMD_RE.match(rest[0]):
        return f"{exe} {rest[0]}"
    return exe


def attrs_of(command: str) -> tuple[str, ...]:
    """Канонический набор атрибутов: флаги + ключи `--attr key=value`.

    Шум отбрасывается: ключи-«пустышки» (`--attr patch=...`, `content=...`) и
    значения-хеши/пути/длинные тексты; флаги оформления (`--color`, `-v`).
    """
    argv = _unwrap(argv_of(command))
    out: set[str] = set()
    i = 0
    while i < len(argv):
        tok = argv[i]
        if ATTR_RE.match(tok) and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            key = key.strip()
            if key and key.lower() not in NOISE_ATTR_KEYS and not _noisy_value(value):
                out.add(f"attr:{key}")
            i += 2
            continue
        if tok.startswith("--") and len(tok) > 2:
            name = tok.split("=", 1)[0]
            if name not in NOISE_FLAGS:
                out.add(name)
        elif tok.startswith("-") and len(tok) > 1:
            if tok not in NOISE_FLAGS:
                out.add(tok)
        i += 1
    return tuple(sorted(out))


def estimate_tokens(text: str) -> int:
    """Оценка токенов вывода: bytes // 4 (как в _metrics.py)."""
    return len(text.encode("utf-8", errors="replace")) // 4


def redact(text: str) -> str:
    """Маскировать секреты в команде (F1); остальной текст не меняется."""
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def iter_calls(
    con: sqlite3.Connection,
    project: str = "all",
    since_ms: int | None = None,
    until_ms: int | None = None,
    progress: bool = False,
    redact_secrets: bool = True,
):
    """Один проход по part: вызывает yield по каждому tool-вызову с командой."""
    where: list[str] = []
    params: list = []
    if project not in ("all", "*"):
        where.append("s.directory like ?")
        params.append(f"%{project}%")
    if since_ms is not None:
        where.append("p.time_created >= ?")
        params.append(since_ms)
    if until_ms is not None:
        where.append("p.time_created < ?")
        params.append(until_ms)
    sql = (
        "select p.id, p.session_id, p.time_created, p.data "
        "from part p join session s on s.id = p.session_id "
        "where (p.data like '%\"type\": \"tool\"%' or p.data like '%\"type\":\"tool\"%')"
    )
    if where:
        sql += " and " + " and ".join(where)
    sql += " order by p.session_id, p.time_created, p.rowid"

    seen = 0
    for pid, sid, tc, data in con.execute(sql, params):
        seen += 1
        if progress and seen % 20000 == 0:
            print(f"  ... {seen} tool-частей", file=sys.stderr)
        try:
            obj = json.loads(data)
        except json.JSONDecodeError:
            continue
        if obj.get("type") != "tool":
            continue
        state = obj.get("state") or {}
        inp = state.get("input") or {}
        command = inp.get("command")
        if not isinstance(command, str) or not command.strip():
            continue
        output = state.get("output")
        if not isinstance(output, str):
            output = ""
        yield {
            "part_id": pid,
            "session_id": sid,
            "time_ms": tc,
            "tool": obj.get("tool") or "",
            "status": state.get("status") or "",
            "command": redact(command.strip()) if redact_secrets else command.strip(),
            "output_chars": len(output),
            "output_bytes": len(output.encode("utf-8", errors="replace")),
            "tokens": estimate_tokens(output),
        }


def percentile(values: list[int], p: float) -> int:
    """Персентиль по списку (p в 0..100); пустой список → 0."""
    if not values:
        return 0
    xs = sorted(values)
    k = max(0, min(len(xs) - 1, int(round((p / 100.0) * (len(xs) - 1)))))
    return xs[k]


def build_stats(calls) -> dict:
    """Агрегирует поток вызовов в отчёт (семейства, команды, наборы атрибутов)."""
    fam = collections.defaultdict(lambda: {
        "calls": 0, "errors": 0, "empty": 0, "chars": 0, "bytes": 0,
        "tokens": 0, "sizes": [], "commands": set(), "signatures": set(),
    })
    per_cmd: dict[str, dict] = {}
    per_sig: dict[tuple[str, tuple[str, ...]], dict] = {}
    tools: collections.Counter = collections.Counter()
    sessions: set[str] = set()
    noise_calls = 0
    total = {"calls": 0, "errors": 0, "empty": 0, "chars": 0, "bytes": 0, "tokens": 0}

    for c in calls:
        if is_noise_command(c["command"]):
            noise_calls += 1
            continue
        command = c["command"]
        family = family_of(command)
        attrs = attrs_of(command)
        tokens = c["tokens"]
        sessions.add(c["session_id"])
        tools[c["tool"]] += 1

        f = fam[family]
        f["calls"] += 1
        f["chars"] += c["output_chars"]
        f["bytes"] += c["output_bytes"]
        f["tokens"] += tokens
        f["sizes"].append(tokens)
        f["commands"].add(command)
        f["signatures"].add(attrs)
        if c["status"] == "error":
            f["errors"] += 1
        if c["output_chars"] == 0:
            f["empty"] += 1

        total["calls"] += 1
        total["chars"] += c["output_chars"]
        total["bytes"] += c["output_bytes"]
        total["tokens"] += tokens
        if c["status"] == "error":
            total["errors"] += 1
        if c["output_chars"] == 0:
            total["empty"] += 1

        e = per_cmd.setdefault(command, {
            "calls": 0, "tokens": 0, "chars": 0, "errors": 0,
            "family": family, "attrs": attrs,
        })
        e["calls"] += 1
        e["tokens"] += tokens
        e["chars"] += c["output_chars"]
        e["errors"] += 1 if c["status"] == "error" else 0

        s = per_sig.setdefault((family, attrs), {
            "calls": 0, "tokens": 0, "chars": 0, "errors": 0, "commands": set(),
        })
        s["calls"] += 1
        s["tokens"] += tokens
        s["chars"] += c["output_chars"]
        s["errors"] += 1 if c["status"] == "error" else 0
        s["commands"].add(command)

    families = []
    for name, f in fam.items():
        sizes = f.pop("sizes")
        families.append({
            "family": name,
            "calls": f["calls"],
            "unique_commands": len(f["commands"]),
            "unique_attr_sets": len(f["signatures"]),
            "errors": f["errors"],
            "empty": f["empty"],
            "chars": f["chars"],
            "bytes": f["bytes"],
            "tokens": f["tokens"],
            "p50": percentile(sizes, 50),
            "p95": percentile(sizes, 95),
            "max": max(sizes, default=0),
        })
    families.sort(key=lambda r: (-r["tokens"], -r["calls"], r["family"]))
    for i, row in enumerate(families, 1):
        row["rank"] = i

    commands = sorted(
        ({"command": cmd, **v} for cmd, v in per_cmd.items()),
        key=lambda r: (-r["calls"], -r["tokens"], r["command"]),
    )
    signatures = sorted(
        ({"family": k[0], "attrs": list(k[1]), **{
            "calls": v["calls"], "tokens": v["tokens"], "chars": v["chars"],
            "errors": v["errors"], "unique_commands": len(v["commands"]),
        }} for k, v in per_sig.items()),
        key=lambda r: (-r["tokens"], -r["calls"], r["family"]),
    )
    return {
        "totals": {**total, "sessions": len(sessions), "unique_families": len(fam),
                   "noise_calls": noise_calls,
                   "raw_calls": total["calls"] + noise_calls},
        "tools": dict(tools.most_common()),
        "families": families,
        "commands": commands,
        "signatures": signatures,
    }


def _pct(x: int, y: int) -> str:
    return f"{(100.0 * x / y):.1f}" if y else "0.0"


def render_markdown(stats: dict, meta: dict, top: int = 25, big: int = 1000,
                    min_sig_calls: int = 2) -> str:
    t = stats["totals"]
    lines = [
        "# Статистика команд из истории Kilo",
        "",
        f"- БД: `{meta['db']}`",
        f"- Окно: {meta['window']}",
        f"- Сессий: {t['sessions']}; вызовов с командой: {t['calls']}; "
        f"семейств: {t['unique_families']}",
        f"- Отфильтровано шума (патчи/heredoc/inline-код): {t['noise_calls']} "
        f"из {t['raw_calls']}",
        f"- Токены вывода (оценка bytes//4): {t['tokens']:,}; "
        f"символов: {t['chars']:,}",
        f"- Ошибок: {t['errors']} ({_pct(t['errors'], t['calls'])}%); "
        f"пустых выводов: {t['empty']} ({_pct(t['empty'], t['calls'])}%)",
        "",
        "## Топ семейств по токенам вывода",
        "",
        "| # | Семейство | Вызовов | Уник. команд | Уник. атр. наборов | "
        "Ошибки, % | Пустые, % | Токены | Доля, % | p50 | p95 | max |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in stats["families"][:top]:
        lines.append(
            f"| {row['rank']} | `{row['family']}` | {row['calls']} | "
            f"{row['unique_commands']} | {row['unique_attr_sets']} | "
            f"{_pct(row['errors'], row['calls'])} | "
            f"{_pct(row['empty'], row['calls'])} | {row['tokens']:,} | "
            f"{_pct(row['tokens'], t['tokens'])} | {row['p50']} | {row['p95']} | "
            f"{row['max']} |"
        )
    lines += [
        "",
        f"## Топ наборов атрибутов (крупные вызовы ≥ {big} токенов)",
        "",
        "| Семейство | Атрибуты | Вызовов | Уник. команд | Токены |",
        "|---|---|---:|---:|---:|",
    ]
    big_rows = [r for r in stats["signatures"]
                if r["tokens"] >= big and r["calls"] >= min_sig_calls][:top]
    if not big_rows:
        lines.append("| — | — | 0 | 0 | 0 |")
    for row in big_rows:
        attrs = " ".join(row["attrs"]) or "—"
        lines.append(
            f"| `{row['family']}` | `{attrs}` | {row['calls']} | "
            f"{row['unique_commands']} | {row['tokens']:,} |"
        )
    lines += [
        "",
        "## Топ команд по повторам",
        "",
        "| Команда | Вызовов | Токены всего | Ошибок |",
        "|---|---:|---:|---:|",
    ]
    for row in stats["commands"][:top]:
        cmd = row["command"].replace("|", "\\|")
        if len(cmd) > 110:
            cmd = cmd[:107] + "..."
        lines.append(f"| `{cmd}` | {row['calls']} | {row['tokens']:,} | {row['errors']} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Статистика команд из истории Kilo")
    ap.add_argument("--db", default=DEFAULT_DB, help="путь к kilo.db")
    ap.add_argument("--project", default="all", help="подстрока session.directory или all")
    ap.add_argument("--since", default=None, help="YYYY-MM-DD (UTC)")
    ap.add_argument("--until", default=None, help="YYYY-MM-DD (UTC, не включительно)")
    ap.add_argument("--top", type=int, default=25, help="строк в таблицах")
    ap.add_argument("--big", type=int, default=1000, help="порог крупного вызова, токенов")
    ap.add_argument("--min-sig-calls", type=int, default=2,
                    help="минимум вызовов набора атрибутов в таблице")
    ap.add_argument("--json", dest="json_out", default=None, help="куда писать JSON")
    ap.add_argument("--md", dest="md_out", default=None, help="куда писать Markdown")
    ap.add_argument("--progress", action="store_true", help="прогресс в stderr")
    ap.add_argument("--quiet", action="store_true", help="не печатать отчёт в stdout")
    ap.add_argument("--no-redact", action="store_true",
                    help="не маскировать секреты (только для локального анализа)")
    ap.add_argument("--schema", action="store_true",
                    help="напечатать JSON-schema отчёта и выйти")
    args = ap.parse_args(argv)

    if args.schema:
        print(json.dumps(JSON_SCHEMA, ensure_ascii=False, indent=2))
        return 0

    con = open_db(args.db)
    try:
        calls = iter_calls(
            con, project=args.project,
            since_ms=day_ms(args.since), until_ms=day_ms(args.until, end=True),
            progress=args.progress,
            redact_secrets=not args.no_redact,
        )
        stats = build_stats(calls)
    finally:
        con.close()

    window = f"{args.since or '...'} — {args.until or '...'} (UTC)"
    meta = {"db": str(Path(args.db).expanduser()), "window": window,
            "project": args.project}
    md = render_markdown(stats, meta, top=args.top, big=args.big,
                         min_sig_calls=args.min_sig_calls)

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps({"schema_version": SCHEMA_VERSION, "meta": meta, **stats},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if args.md_out:
        Path(args.md_out).write_text(md, encoding="utf-8")
    if not args.quiet:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

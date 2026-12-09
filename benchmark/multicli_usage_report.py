#!/usr/bin/env python3
"""Отчёт по реальному использованию multi-cli из истории сессий Kilo Code.

НАЗНАЧЕНИЕ
----------
«Логи» здесь = история сессий в SQLite-базе Kilo (`kilo.db`). Для каждого
вызова multi-exec/multi-search скрипт восстанавливает:

    команду -> её вывод -> промежуточное рассуждение перед вызовом ->
    последующие чтения spill-файлов из вывода (path / --expand / read tool)

и считает реальную экономию: долю вызовов, где полный вывод так и не читали,
умноженную на `net_saved` из метрик `cli-results/**/_metrics.jsonl`.

ИСТОЧНИКИ
---------
`kilo.db` (read-only), таблицы:
  part     — `type=tool, tool=bash` с `state.input.command`/`state.output`;
             `type=reasoning` с `text` (ближайшая перед вызовом);
             `type=tool, tool=read` с `input.filePath` (чтения);
  message  — `data.role=user` задаёт границу «того же хода»;
  session  — `directory`/`agent`/`title`/`model` для контекста.

Метрики (JSONL, v1 и v2): `cli-results/_metrics/*.jsonl` и
`cli-results/*/_metrics.jsonl`; записи дедуплицируются.

КАК СЧИТАЕТСЯ ЭКОНОМИЯ
-----------------------
  no_read_rate      = вызовы без любого чтения / вызовы со spill
  no_full_read_rate = вызовы без полного чтения / вызовы со spill
  realized          = Σ net_saved × no_full_read_rate

Полное чтение = `.stdout/.stderr/.read/.binary` или `--expand`.
Чтение `.view`/`.errors` — компактные производные, экономию не отменяет.
Чтение засчитывается только до следующего multi-вызова или сообщения user.

ОГРАНИЧЕНИЯ
-----------
* Атрибуция чтений эвристическая (поиск пути в input последующих tool-частей).
* Метрики и история сессий покрывают не идеально один и тот же набор вызовов,
  поэтому `realized` — верхняя оценка.
* Цифры дрейфуют: сам прогон вызывает multi-exec и дописывает метрики.
* Скрипт не пишет в анализируемые файлы; `kilo.db` открывается `mode=ro`.

Скрипт автономный: только стандартная библиотека Python 3.10+.

ПРИМЕРЫ
-------
    python3 benchmark/multicli_usage_report.py                 # проект репозитория
    python3 benchmark/multicli_usage_report.py --project all --all-time
    python3 benchmark/multicli_usage_report.py --since 2026-12-08 \
        --until 2026-12-09 --out-dir /tmp

ВЫХОД (по умолчанию в benchmark/)
---------------------------------
    multicli-usage-report.json        сводка + все вызовы
    multicli-usage-invocations.jsonl  по одному вызову на строку
    multicli-usage-report.md          человекочитаемый отчёт
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

UTC = dt.timezone.utc
DEFAULT_DB = os.path.expanduser("~/.local/share/kilo/kilo.db")
REPO_ROOT = Path(__file__).resolve().parent.parent

# Вызов multi-cli: в первой строке (или цепочке ; && ||) стоит multi-exec /
# multi-search либо `python3 -m multi_cli.exec|search`. Тела heredoc не смотрим.
MULTI_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:(?:bash|sh)\s+)?(?:[^\s;&|]*/)?"
    r"multi-(?:exec|search)(?:\.sh)?(?=\s|$)"
)
PY_MULTI_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:[^\s;&|]*\s+)*python3?\s+-m\s+"
    r"multi_cli\.(?:exec|search)(?=\s|$)"
)
ID_RE = re.compile(r"""(?:--cmd|--read)\s+["']?id=([A-Za-z0-9_-]{1,64})\s*::""")
EXPAND_RE = re.compile(r"--expand\s+([A-Za-z0-9_-]{1,64})")
PATH_SUFFIXES = (".stdout", ".stderr", ".read", ".binary", ".view", ".errors")


def is_multi_command(cmd: str) -> bool:
    """True, если команда действительно запускает multi-cli.

    Смотрим первые строки (setup/цепочки `; && ||`), но останавливаемся на
    начале heredoc, чтобы не поймать упоминание `multi-exec` в тексте скрипта.
    """
    for line in cmd.splitlines()[:12]:
        if MULTI_RE.search(line) or PY_MULTI_RE.search(line):
            return True
        if "<<" in line:
            break
    return False


def parse_ids(cmd: str) -> list[str]:
    """id из `--cmd 'id=X :: ...'` / `--read "id=X :: ..."`, без дублей."""
    out: list[str] = []
    for x in ID_RE.findall(cmd):
        if x not in out:
            out.append(x)
    return out


def walk_paths(obj, paths: set[str]) -> None:
    """Рекурсивно собрать значения ключей `path` (и spill-подобные `file`)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "path" and isinstance(value, str) and value:
                paths.add(value)
            elif key == "file" and isinstance(value, str):
                if "cli-results" in value or value.endswith(PATH_SUFFIXES):
                    paths.add(value)
            else:
                walk_paths(value, paths)
    elif isinstance(obj, list):
        for value in obj:
            walk_paths(value, paths)


def extract_paths(output: str) -> list[str]:
    """Spill-пути из JSON-строк вывода (stdout/stderr/read/view/...)."""
    paths: set[str] = set()
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            walk_paths(json.loads(line), paths)
        except (json.JSONDecodeError, TypeError):
            continue
    out: list[str] = []
    for p in paths:
        p = p[2:] if p.startswith("./") else p
        if p not in out:
            out.append(p)
    return out


def payload_of(inp: dict) -> str:
    """Поля инструмента, где может встретиться путь или команда чтения."""
    chunks: list[str] = []
    for key in ("command", "filePath", "path", "pattern", "glob", "query"):
        value = inp.get(key)
        if isinstance(value, str) and value:
            chunks.append(value[:20000])
    return "\n".join(chunks)


def ms_to_iso(ms: int | None) -> str | None:
    if not ms:
        return None
    return dt.datetime.fromtimestamp(ms / 1000, UTC).isoformat(timespec="seconds")


def day_floor(value: str) -> int:
    return int(dt.datetime.fromisoformat(value).replace(tzinfo=UTC).timestamp() * 1000)


def day_after(value: str) -> int:
    d = dt.datetime.fromisoformat(value).replace(tzinfo=UTC) + dt.timedelta(days=1)
    return int(d.timestamp() * 1000)


def discover_metrics(explicit: list[str]) -> list[Path]:
    """Найти JSONL-файлы метрик: явные glob'ы или cli-results/** по умолчанию."""
    found: list[Path] = []
    for pattern in explicit:
        found.extend(Path(p) for p in glob.glob(pattern, recursive=True))
    if not explicit:
        found.extend(REPO_ROOT.glob("cli-results/_metrics/*.jsonl"))
        found.extend(REPO_ROOT.glob("cli-results/*/_metrics.jsonl"))
    uniq: list[Path] = []
    seen: set[str] = set()
    for p in found:
        key = str(p.resolve())
        if p.is_file() and key not in seen:
            seen.add(key)
            uniq.append(p)
    return sorted(uniq)


def load_metrics(paths: list[Path]) -> list[dict]:
    """Прочитать метрики и убрать дубли (v1/v2 пересекаются по ts/id/kind)."""
    records: list[dict] = []
    seen: set[tuple] = set()
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = (
                obj.get("ts"),
                obj.get("kind"),
                obj.get("id"),
                obj.get("batch_id"),
                obj.get("plugin"),
            )
            if key in seen:
                continue
            seen.add(key)
            records.append(obj)
    return records


def summarize_metrics(records: list[dict], paths: list[Path]) -> dict:
    """Свести метрики: baseline/emitted/net_saved по батчам + разрез по плагинам.

    Предпочитает `kind=batch` (итог батча); если батчей нет — `kind=emit`.
    """
    rows = [
        r
        for r in records
        if r.get("kind") in (None, "row")
        and ("tokens_est" in r or "tokens_saved" in r)
    ]
    batches = [r for r in records if r.get("kind") == "batch"]
    source = "batch"
    if not batches:
        batches = [r for r in records if r.get("kind") == "emit"]
        source = "emit"

    baseline = sum(r.get("tokens_baseline") or 0 for r in batches)
    emitted = sum(r.get("tokens_emitted") or 0 for r in batches)
    net_saved = sum(r.get("net_saved") or 0 for r in batches)

    by_plugin: dict[str, dict] = collections.defaultdict(
        lambda: {"rows": 0, "applied": 0, "tokens_est": 0, "tokens_saved": 0}
    )
    for r in rows:
        plugin = r.get("plugin") or "?"
        item = by_plugin[plugin]
        item["rows"] += 1
        if r.get("state") == "applied":
            item["applied"] += 1
        item["tokens_est"] += r.get("tokens_est") or 0
        item["tokens_saved"] += r.get("tokens_saved") or 0

    return {
        "files": [str(p) for p in paths],
        "records": len(records),
        "rows": len(rows),
        "batches": len(batches),
        "source": source,
        "states": dict(collections.Counter(r.get("state") for r in rows)),
        "tokens_baseline": baseline,
        "tokens_emitted": emitted,
        "net_saved": net_saved,
        "savings_pct": round((baseline - emitted) * 100 / baseline, 2) if baseline else None,
        "row_tokens_est": sum(r.get("tokens_est") or 0 for r in rows),
        "row_tokens_saved": sum(r.get("tokens_saved") or 0 for r in rows),
        "by_plugin": dict(
            sorted(by_plugin.items(), key=lambda kv: kv[1]["tokens_saved"], reverse=True)
        ),
    }


def load_user_times(con: sqlite3.Connection) -> dict[str, list[int]]:
    """Времена пользовательских сообщений: граница «того же хода» агента."""
    out: dict[str, list[int]] = collections.defaultdict(list)
    for sid, tc, data in con.execute(
        "select session_id, time_created, data from message"
    ):
        if '"role": "user"' in data or '"role":"user"' in data:
            out[sid].append(tc or 0)
    for values in out.values():
        values.sort()
    return out


def load_sessions(con: sqlite3.Connection) -> dict[str, dict]:
    """Карта session_id -> directory/agent/title/model/parent_id."""
    cur = con.execute(
        "select id, directory, title, agent, parent_id, model, "
        "time_created, time_updated from session"
    )
    out: dict[str, dict] = {}
    for row in cur:
        out[row[0]] = {
            "directory": row[1],
            "title": row[2],
            "agent": row[3],
            "parent_id": row[4],
            "model": row[5],
            "time_created": row[6],
            "time_updated": row[7],
        }
    return out


def collect_parts(
    con: sqlite3.Connection,
    project: str,
    since_ms: int | None,
    until_ms: int | None,
    progress: bool,
) -> tuple[list[dict], dict[str, list[tuple]]]:
    """Один проход по part: вызовы multi-cli + действия для поиска чтений."""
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
        "from part p join session s on s.id = p.session_id"
    )
    if where:
        sql += " where " + " and ".join(where)
    sql += " order by p.session_id, p.time_created, p.rowid"

    invocations: list[dict] = []
    actions: dict[str, list[tuple]] = collections.defaultdict(list)
    last_reasoning: dict[str, str] = {}
    seen = 0
    for pid, sid, tc, data in con.execute(sql, params):
        seen += 1
        if progress and seen % 20000 == 0:
            print(f"  ... {seen} parts", file=sys.stderr)
        if '"type": "tool"' not in data and '"type":"tool"' not in data:
            if '"type": "reasoning"' in data or '"type":"reasoning"' in data:
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") == "reasoning" and obj.get("text"):
                    last_reasoning[sid] = obj["text"]
            continue
        try:
            obj = json.loads(data)
        except json.JSONDecodeError:
            continue
        if obj.get("type") != "tool":
            continue
        state = obj.get("state") or {}
        inp = state.get("input") or {}
        tool = obj.get("tool")
        payload = payload_of(inp)
        actions[sid].append((tc or 0, pid, tool, payload))
        cmd = inp.get("command") or ""
        if tool != "bash" or not is_multi_command(cmd):
            continue
        output = state.get("output") or ""
        invocations.append(
            {
                "part_id": pid,
                "session_id": sid,
                "time_ms": tc,
                "time": ms_to_iso(tc),
                "tool": tool,
                "status": state.get("status"),
                "command": cmd,
                "ids": parse_ids(cmd),
                "spill_paths": extract_paths(output),
                "output_chars": len(output),
                "output_excerpt": output[:1200],
                "reasoning": (last_reasoning.get(sid) or "")[:2000],
                "reads": [],
                "has_read": False,
                "full_read": False,
            }
        )
    return invocations, actions


def read_kind(how: str, target: str) -> str:
    """full = прочитан полный вывод; view/errors — компактные производные."""
    if how == "expand":
        return "full"
    if target.endswith(".view"):
        return "view"
    if target.endswith(".errors"):
        return "errors"
    if target.endswith((".stdout", ".stderr", ".read", ".binary", ".groups")):
        return "full"
    return "other"


def attach_reads(
    invocations: list[dict],
    actions: dict[str, list[tuple]],
    user_times: dict[str, list[int]],
) -> None:
    """Чтение засчитывается только до следующего multi-вызова или сообщения user."""
    multi_times: dict[str, list[int]] = collections.defaultdict(list)
    for inv in invocations:
        multi_times[inv["session_id"]].append(inv["time_ms"] or 0)
    for values in multi_times.values():
        values.sort()

    for inv in invocations:
        sid = inv["session_id"]
        tc = inv["time_ms"] or 0
        paths = inv["spill_paths"]
        ids = set(inv["ids"])

        later_multi = [t for t in multi_times.get(sid, ()) if t > tc]
        next_multi = later_multi[0] if later_multi else None
        later_user = [t for t in user_times.get(sid, ()) if t > tc]
        next_user = later_user[0] if later_user else None
        limit = min(x for x in (next_multi, next_user) if x is not None) if (
            next_multi is not None or next_user is not None
        ) else None

        hits: list[dict] = []
        for atc, pid, tool, payload in actions.get(sid, ()):
            if atc <= tc:
                continue
            if next_user is not None and atc >= next_user:
                break
            if limit is not None and atc > limit:
                break
            how = None
            target = None
            if paths:
                target = next((p for p in paths if p in payload), None)
                if target:
                    how = "path"
                else:
                    target = next(
                        (p for p in paths if os.path.basename(p) in payload), None
                    )
                    if target:
                        how = "basename"
            if how is None:
                for exp in EXPAND_RE.findall(payload):
                    if exp in ids:
                        how = "expand"
                        target = exp
                        break
            if how:
                hits.append(
                    {
                        "time": ms_to_iso(atc),
                        "time_ms": atc,
                        "part_id": pid,
                        "tool": tool,
                        "how": how,
                        "target": target or "",
                        "kind": read_kind(how, target or ""),
                        "snippet": payload.replace("\n", " ")[:300],
                    }
                )
                if len(hits) >= 5:
                    break
        inv["reads"] = hits
        inv["has_read"] = bool(hits)
        inv["full_read"] = any(h["kind"] == "full" for h in hits)


def md_row(cells: list) -> str:
    return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def write_markdown(report: dict, invocations: list[dict], path: Path, examples: int) -> None:
    """Человекочитаемый отчёт: сводка, метрики, таблица и примеры."""
    inv = report["invocations"]
    m = report["metrics"]
    est = report["estimate"]
    scope = report["scope"]
    out: list[str] = []
    out.append("# multi-cli: реальное использование и экономия\n")
    out.append(f"Сгенерировано: `{report['generated_at']}`\n")
    out.append(
        f"Источник: `{report['db']}` (история сессий).\n"
    )
    out.append(
        f"Область: project=`{scope['project']}`, "
        f"since=`{scope['since'] or '—'}`, until=`{scope['until'] or '—'}`.\n"
    )

    out.append("## Сводка\n")
    out.append(md_row(["Метрика", "Значение"]))
    out.append(md_row(["---", "---:"]))
    out.append(md_row(["Вызовов multi-cli", inv["total"]]))
    out.append(md_row(["Из них со spill-файлами", inv["with_spill"]]))
    out.append(md_row(["Без spill (inline/read)", inv["without_spill"]]))
    out.append(md_row(["Полный вывод читали (.stdout/--expand)", inv["full_read"]]))
    out.append(md_row(["Полный вывод НЕ читали", inv["no_full_read"]]))
    out.append(
        md_row(
            ["**Доля без полного чтения**", f"**{pct(inv['no_full_read_rate'])}**"]
        )
    )
    out.append(md_row(["Любое чтение (вкл. .view/.errors)", inv["read"]]))
    out.append(md_row(["Совсем без чтений", inv["no_read"]]))
    out.append(md_row(["Чтений через `--expand`", inv["expand"]]))
    out.append("")

    out.append("## Токены (наши метрики)\n")
    out.append(md_row(["Метрика", "Значение"]))
    out.append(md_row(["---", "---:"]))
    out.append(md_row(["Записей метрик", m["records"]]))
    out.append(md_row(["Строк (row)", m["rows"]]))
    out.append(md_row(["Батчей", m["batches"]]))
    out.append(md_row(["tokens_baseline", m["tokens_baseline"]]))
    out.append(md_row(["tokens_emitted", m["tokens_emitted"]]))
    out.append(md_row(["net_saved", m["net_saved"]]))
    out.append(md_row(["Сжатие", pct((m["savings_pct"] or 0) / 100)]))
    out.append(md_row(["**Оценка реальной экономии**", f"**{est['realized_saved_tokens']}**"]))
    out.append("")
    out.append(
        "`realized = net_saved × доля_без_полного_чтения`. Полным считается чтение\n"
        "`.stdout/.stderr/.read/.binary` и `--expand`; чтение `.view`/`.errors` —\n"
        "компактные производные и экономию не отменяют.\n"
    )

    out.append("## По плагинам (top)\n")
    out.append(md_row(["Плагин", "Строк", "applied", "tokens_est", "tokens_saved"]))
    out.append(md_row(["---", "---:", "---:", "---:", "---:"]))
    for plugin, item in list(m["by_plugin"].items())[:15]:
        out.append(
            md_row([plugin, item["rows"], item["applied"], item["tokens_est"], item["tokens_saved"]])
        )
    out.append("")

    out.append("## Вызовы\n")
    out.append(md_row(["#", "время", "сессия", "агент", "статус", "чтение", "id", "команда"]))
    out.append(md_row(["---:", "---", "---", "---", "---", "---", "---", "---"]))
    for n, i in enumerate(invocations[: max(0, examples)], 1):
        out.append(
            md_row(
                [
                    n,
                    i["time"] or "—",
                    (i["session_id"] or "")[:18],
                    i["agent"] or "—",
                    i["status"] or "—",
                    "full" if i.get("full_read") else ("view" if i["has_read"] else "**нет**"),
                    ",".join(i["ids"]) or "—",
                    i["command"].splitlines()[0][:110] if i["command"] else "—",
                ]
            )
        )
    out.append("")

    out.append("## Примеры: команда + вывод + рассуждение + чтение\n")
    shown = 0
    for i in invocations:
        if not i["spill_paths"] or shown >= max(0, examples):
            continue
        shown += 1
        out.append(
            f"### {i['time']} · `{','.join(i['ids']) or '—'}` · "
            f"{'FULL READ' if i.get('full_read') else ('view read' if i['has_read'] else '**no-read**')}\n"
        )
        out.append("```text")
        out.append("CMD: " + i["command"].splitlines()[0][:500])
        if i["reasoning"]:
            out.append("REASONING: " + i["reasoning"].replace("\n", " ")[:500])
        out.append("OUTPUT: " + i["output_excerpt"].replace("\n", " ")[:500])
        if i["reads"]:
            for h in i["reads"]:
                out.append(f"READ[{h['how']}/{h['tool']}]: {h['snippet'][:300]}")
        else:
            out.append("READ: — (полный вывод не читали)")
        out.append("```\n")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> tuple[dict, list[dict]]:
    """Собрать сводку и список вызовов по аргументам CLI.

    Окно по умолчанию (если не `--all-time` и не заданы `--since/--until`)
    совпадает с диапазоном метрик, чтобы токены и поведение были сопоставимы.
    """
    db = Path(args.db)
    if not db.is_file():
        raise SystemExit(f"kilo.db not found: {db}")

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    sessions = load_sessions(con)
    user_times = load_user_times(con)

    metrics_paths = discover_metrics(args.metrics)
    metrics_records = load_metrics(metrics_paths)
    metrics = summarize_metrics(metrics_records, metrics_paths)

    # Окно по умолчанию совпадает с диапазоном метрик, иначе цифры несопоставимы.
    since_ms = day_floor(args.since) if args.since else None
    until_ms = day_after(args.until) if args.until else None
    if not args.all_time and metrics_records:
        stamps = [r.get("ts") for r in metrics_records if r.get("ts")]
        if stamps:
            if since_ms is None:
                since_ms = day_floor(min(stamps)[:10])
            if until_ms is None:
                until_ms = day_after(max(stamps)[:10])
    if args.all_time:
        since_ms = until_ms = None

    if args.project == "all":
        project = "all"
    elif args.project:
        project = args.project
    else:
        project = REPO_ROOT.name

    invocations, actions = collect_parts(
        con, project, since_ms, until_ms, progress=not args.quiet
    )
    attach_reads(invocations, actions, user_times)

    for inv in invocations:
        s = sessions.get(inv["session_id"], {})
        inv["project"] = s.get("directory")
        inv["session_title"] = s.get("title")
        inv["agent"] = s.get("agent")
        inv["parent_session_id"] = s.get("parent_id")

    eligible = [i for i in invocations if i["spill_paths"]]
    no_read = [i for i in eligible if not i["has_read"]]
    read = [i for i in eligible if i["has_read"]]
    full_read = [i for i in eligible if i.get("full_read")]
    no_full = [i for i in eligible if not i.get("full_read")]
    expand = [i for i in read if any(h["how"] == "expand" for h in i["reads"])]
    no_read_rate = len(no_read) / len(eligible) if eligible else None
    no_full_rate = len(no_full) / len(eligible) if eligible else None
    realized = (
        round(metrics["net_saved"] * no_full_rate) if no_full_rate is not None else None
    )

    report = {
        "generated_at": dt.datetime.now(UTC).isoformat(timespec="seconds"),
        "db": str(db),
        "repo_root": str(REPO_ROOT),
        "scope": {
            "project": project,
            "since_ms": since_ms,
            "until_ms": until_ms,
            "since": ms_to_iso(since_ms),
            "until": ms_to_iso(until_ms),
            "all_time": bool(args.all_time),
        },
        "invocations": {
            "total": len(invocations),
            "with_spill": len(eligible),
            "without_spill": len(invocations) - len(eligible),
            "read": len(read),
            "no_read": len(no_read),
            "no_read_rate": round(no_read_rate, 4) if no_read_rate is not None else None,
            "read_rate": round(1 - no_read_rate, 4) if no_read_rate is not None else None,
            "full_read": len(full_read),
            "no_full_read": len(no_full),
            "no_full_read_rate": round(no_full_rate, 4)
            if no_full_rate is not None
            else None,
            "expand": len(expand),
        },
        "metrics": metrics,
        "estimate": {
            "net_saved_tokens": metrics["net_saved"],
            "no_full_read_rate": round(no_full_rate, 4)
            if no_full_rate is not None
            else None,
            "realized_saved_tokens": realized,
            "note": (
                "realized = net_saved * no_full_read_rate; полным считается чтение "
                ".stdout/.stderr/.read/.binary и --expand, но не .view/.errors."
            ),
        },
        "invocations_detail": invocations,
    }
    return report, invocations


def main(argv: list[str] | None = None) -> int:
    """CLI: собрать отчёт, записать JSON/JSONL/MD и напечатать сводку."""
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog=(
            "Метрики:\n"
            "  no_read_rate      = без любого чтения / вызовы со spill\n"
            "  no_full_read_rate = без полного чтения / вызовы со spill\n"
            "  realized          = Σ net_saved × no_full_read_rate\n"
            "Полное чтение = .stdout/.stderr/.read/.binary или --expand."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--db", default=DEFAULT_DB, help="путь к kilo.db")
    ap.add_argument(
        "--project",
        default=None,
        help="подстрока directory сессии (по умолчанию имя каталога репозитория); 'all' — все",
    )
    ap.add_argument("--since", help="YYYY-MM-DD (UTC, включительно)")
    ap.add_argument("--until", help="YYYY-MM-DD (UTC, включительно)")
    ap.add_argument("--all-time", action="store_true", help="без фильтра по времени")
    ap.add_argument(
        "--metrics",
        action="append",
        default=[],
        help="glob файла метрик (можно несколько раз); по умолчанию cli-results/**",
    )
    ap.add_argument(
        "--out-dir",
        default=str(REPO_ROOT / "benchmark"),
        help="куда писать отчёты (дефолт benchmark/)",
    )
    ap.add_argument("--examples", type=int, default=20, help="сколько вызовов в MD")
    ap.add_argument("--quiet", action="store_true", help="не печатать сводку в stdout")
    args = ap.parse_args(argv)

    report, invocations = build_report(args)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "multicli-usage-report.json"
    jsonl_path = out_dir / "multicli-usage-invocations.jsonl"
    md_path = out_dir / "multicli-usage-report.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for item in invocations:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    write_markdown(report, invocations, md_path, args.examples)

    inv = report["invocations"]
    est = report["estimate"]
    if not args.quiet:
        print(f"kilo.db:           {report['db']}")
        print(f"scope:             project={report['scope']['project']} "
              f"{report['scope']['since']}..{report['scope']['until']}")
        print(f"multi-cli calls:   {inv['total']} "
              f"(spill {inv['with_spill']}, inline {inv['without_spill']})")
        print(f"any read / no-read: {inv['read']} / {inv['no_read']} "
              f"({pct(inv['no_read_rate'])} no-read)")
        print(f"full / no-full:     {inv['full_read']} / {inv['no_full_read']} "
              f"({pct(inv['no_full_read_rate'])} no-full-read)")
        print(f"metrics net_saved: {report['metrics']['net_saved']} tokens")
        print(f"realized estimate: {est['realized_saved_tokens']} tokens")
        print(f"written:           {json_path.name}, {jsonl_path.name}, {md_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

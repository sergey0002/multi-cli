#!/usr/bin/env python3
"""kilo_replay.py — реплей команд из истории Kilo через движок плагинов.

Зачем: golden-тесты проверяют отдельные формы вывода, но не то, что
происходит с реальным распределением команд и их вариациями (обёртки
``cd … &&``, ``env``, ``timeout``, ``bash -c``, пайпы, ``2>&1``, ошибки,
пустой вывод). Этот скрипт прогоняет команды истории Kilo (без сырых
выводов — их в репозитории нет) с синтетическими выводами реалистичной
формы и размера и проверяет два свойства:

1. **Нет тупиков** (план 26 §0.1): агент не остаётся без содержимого,
   ответа или ссылки на оригинал — ни в одной вариации.
2. **Реальная экономия токенов**: во сколько раз published-канал
   (view + hint / passthrough / чтение stdout.path) меньше исходного
   вывода; с оценкой на всю историю по весам ``benchmark/kilo-history-stats.json``.

Источник команд — ``benchmark/kilo-history-stats.json`` (команды и размеры
реальные, выводы синтетические: kilo.db в репозиторий не попадает).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STATS = ROOT / "benchmark" / "kilo-history-stats.json"
SAMPLES = ROOT / "tests" / "samples"
GOLDEN = ROOT / "tests" / "golden" / "manifests"

PASSTHROUGH_MAX = 1500          # config.passthrough.max_bytes
PATH_RE = ("stdout.path", "--read", "--expand", "stderr.path", "failures:")
_ERROR_WORDS = ("error", "fatal", "panic", "exception", "traceback",
                "failed", "no such file", "permission denied", "cannot ")


# --- корпус и шаблоны вывода ----------------------------------------------

def load_commands(path: Path = STATS, limit: int = 0) -> list[dict]:
    """Уникальные команды истории, отсортированные по числу вызовов."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    seen: dict[str, dict] = {}
    for item in data.get("commands", []):
        cmd = str(item.get("command", "")).strip()
        if not cmd or cmd in seen:
            continue
        seen[cmd] = item
    commands = sorted(seen.values(), key=lambda c: -int(c.get("calls", 0) or 0))
    return commands[:limit] if limit else commands


def _templates() -> dict[str, list[str]]:
    """plugin -> реальные формы вывода (сэмплы ratchet + golden-входы)."""
    out: dict[str, list[str]] = {}
    for directory in sorted(SAMPLES.iterdir()):
        base_path = directory / "baseline.json"
        input_path = directory / "input.txt"
        if not (directory.is_dir() and base_path.exists() and input_path.exists()):
            continue
        plugin = json.loads(base_path.read_text(encoding="utf-8")).get("plugin")
        if plugin:
            out.setdefault(plugin, []).append(input_path.read_text(encoding="utf-8"))
    for manifest in sorted(GOLDEN.glob("*.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        plugin = data.get("manifest")
        for case in data.get("cases", []):
            text = case.get("input") or ""
            if text.strip():
                out.setdefault(plugin, []).append(text)
    return out


def _error_templates() -> dict[str, str]:
    """plugin -> реалистичный stderr из golden-кейса с ошибкой."""
    out: dict[str, str] = {}
    for manifest in sorted(GOLDEN.glob("*.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        plugin = data.get("manifest")
        for case in data.get("cases", []):
            err = case.get("stderr") or ""
            if err.strip() and int(case.get("exit", 0) or 0) != 0:
                out.setdefault(plugin, err)
    return out


def synthesize(plugin: str, target_chars: int, templates: dict[str, list[str]],
               seed: str) -> str:
    """Вывод реалистичной формы и размера (детерминированно по команде)."""
    choices = templates.get(plugin) or templates.get("generic") or []
    if not choices:
        choices = ["line 0: ok\n", "result: done\n"]
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    text = choices[digest[0] % len(choices)]
    if not text.strip():
        return ""
    if len(text) >= target_chars:
        return text[:target_chars]
    lines = [ln for ln in text.splitlines() if ln.strip()] or [text.strip()]
    out: list[str] = []
    size = 0
    index = 0
    while size < target_chars and index < 200000:
        line = lines[index % len(lines)]
        if index >= len(lines):
            # Повторы обязаны отличаться: иначе dedup/preview дадут
            # фиктивную «экономию» на синтетическом выводе.
            line = f"{line} # {index}"
        out.append(line)
        size += len(line) + 1
        index += 1
    return "\n".join(out) + "\n"


# --- вариации команд ------------------------------------------------------

def variations(cmd: str) -> list[tuple[str, str, int, bool]]:
    """``(label, command, exit, empty_stdout)`` — вариации одной команды."""
    out: list[tuple[str, str, int, bool]] = [("base", cmd, 0, False)]
    wrapped = [
        ("cd", f"cd /repo && {cmd}"),
        ("env", f"env CI=1 {cmd}"),
        ("timeout", f"timeout 30 {cmd}"),
        ("nohup", f"nohup {cmd}"),
        ("nice", f"nice -n 10 {cmd}"),
        ("pipe", f"{cmd} | tail -20"),
        ("stderr_merge", f"{cmd} 2>&1"),
        ("or_true", f"{cmd} || true"),
    ]
    for label, command in wrapped:
        out.append((label, command, 0, False))
    if "'" not in cmd and '"' not in cmd:
        out.append(("shell_c", f"bash -c '{cmd}'", 0, False))
    first = cmd.split()[0] if cmd.split() else ""
    if first and "/" not in first:
        out.append(("path_prefix", f"/usr/bin/{cmd}", 0, False))
    out.append(("failure", cmd, 1, False))
    out.append(("empty", cmd, 0, True))
    return out


# --- прогон и аудит ------------------------------------------------------

def _run(cmd: str, text: str, err: str, code: int, ident: str,
         root: str) -> dict:
    os.environ["MULTI_CLI_RESULTS"] = root
    os.environ.pop("MULTI_CLI_CONFIG", None)
    from multi_cli import store
    from multi_cli.plugins import process
    row = {
        "id": ident, "cmd": cmd, "status": "ok" if code == 0 else "error",
        "exit": code,
        "stdout": store.spill(ident, "stdout", text),
        "stderr": store.spill(ident, "stderr", err),
        "attrs": {},
    }
    return process(row, {})


def _view_text(row: dict) -> str | None:
    if not row.get("view"):
        return None
    return Path(row["view"]["path"]).read_text(encoding="utf-8")


def audit_row(row: dict, raw: str, err: str) -> list[str]:
    """Тупики плана 26 §0.1: агент без содержимого, ответа или ссылки."""
    reasons: list[str] = []
    proc = row.get("processing") or {}
    applied = [str(a) for a in (proc.get("applied") or [])]
    state = proc.get("state")
    view = _view_text(row)
    hint = row.get("hint") or ""
    code = int(row.get("exit", 0) or 0)
    sidecar = bool(row.get("errors"))
    original = bool(row.get("original"))

    if code == 0 and not raw.strip() and not err.strip():
        plugin = str(proc.get("plugin") or "").split("->")[0]
        # Без плагина пустой stdout виден как есть (ничего не потеряно);
        # тупик — только если плагин обработал команду и молча опубликовал пустоту.
        if (plugin not in ("", "generic")
                and not any(a.startswith("on_empty") for a in applied)
                and not hint and not (view or "").strip()):
            reasons.append("empty_without_hint")

    if code != 0:
        reason_in_view = bool(view) and (
            "verdict: failed" in view
            or any(word in view.lower() for word in _ERROR_WORDS))
        if (not reason_in_view and not sidecar and not err.strip()
                and not original):
            reasons.append("failure_without_reason")

    if any(a.startswith("refuse:") for a in applied) and not original:
        reasons.append("refuse_without_original")

    if state == "skipped_no_answer" and not hint:
        reasons.append("skipped_no_answer_without_hint")

    if view and ("… [" in view or "omitted:" in view):
        has_where = "where: " in view and "where: none" not in view
        stdout_path = (row.get("stdout") or {}).get("path", "")
        has_ref = (any(p in hint for p in PATH_RE)
                   or bool(stdout_path) and stdout_path in hint)
        if not has_where and not has_ref:
            reasons.append("truncated_without_reference")

    if view is not None and not view.strip() and raw.strip():
        reasons.append("empty_view_nonempty_raw")

    if (view and view.startswith("verdict: ok") and "items: none" in view
            and "where: none" in view and raw.strip()):
        counts = re.search(r"^counts: (.+)$", view, re.M)
        keys = {part.split("=")[0] for part in (counts.group(1).split()
                                               if counts else [])}
        if keys and keys <= {"lines", "errors"}:
            # generic `ok lines=N` вместо digest: содержимое stdout потеряно.
            reasons.append("answer_without_content")

    return reasons


def published_tokens(row: dict, raw: str, count) -> tuple[int, str]:
    """Токены published-канала и его вид (view/passthrough/read)."""
    from multi_cli import tokens
    view = _view_text(row)
    if view is not None:
        return count(view) + count(row.get("hint") or ""), "view"
    ptext = row.get("_passthrough_text")
    if ptext:
        return count(ptext), "passthrough"
    if len(raw.encode("utf-8", errors="replace")) <= PASSTHROUGH_MAX:
        return count(raw), "passthrough"
    # Без view и без passthrough агент читает stdout.path — это стоит
    # столько же, сколько исходный вывод, плюс подсказка/путь.
    meta = (row.get("stdout") or {}).get("path", "")
    return count(raw) + count(row.get("hint") or "") + count(meta), "read"


def replay(limit: int = 0, variation_limit: int = 0, seed: str = "",
           variation_commands: int = 0) -> dict:
    """Прогнать команды (и их вариации) через движок и собрать отчёт."""
    from multi_cli import tokens
    from multi_cli.plugins import _dispatch, _pyplugin
    _pyplugin._ensure_loaded()
    count = tokens.count
    templates = _templates()
    errors = _error_templates()
    commands = load_commands(limit=limit)
    root = tempfile.mkdtemp(prefix="mc-kilo-replay-")

    report: dict = {
        "schema": 1,
        "source": str(STATS.relative_to(ROOT)),
        "commands": len(commands),
        "runs": 0,
        "dead_ends": {},
        "examples": {},
        "raw_tokens": 0,
        "published_tokens": 0,
        "channels": {},
        "by_plugin": {},
        "wrapper_mismatch": [],
        "unmatched": 0,
        "matched": 0,
    }
    wrapper_labels = {"cd", "env", "timeout", "nohup", "nice", "shell_c",
                      "path_prefix"}

    def record(reason: str, cmd: str, label: str) -> None:
        report["dead_ends"][reason] = report["dead_ends"].get(reason, 0) + 1
        bucket = report["examples"].setdefault(reason, [])
        if len(bucket) < 5:
            bucket.append({"variation": label, "cmd": cmd})

    for index, item in enumerate(commands):
        cmd = item["command"]
        calls = int(item.get("calls", 1) or 1)
        chars = int(item.get("chars", 0) or 0)
        # Реальный средний размер вывода; почти нулевой — считать пустым,
        # иначе «экономия» на пустых командах будет фиктивной.
        target = min(20000, chars // max(calls, 1))
        if target < 80:
            target = 0
        argv = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
        match_argv, _wraps = _dispatch.unwrap_wrappers(argv)
        cls = _pyplugin.match(tuple(match_argv))
        plugin = cls.name if cls is not None else "generic"
        if cls is None:
            report["unmatched"] += 1
        else:
            report["matched"] += 1
        text = synthesize(plugin, target, templates, seed + cmd)
        err = errors.get(plugin) or "error: simulated failure\n"

        variants = variations(cmd)
        if variation_commands and index >= variation_commands:
            variants = variants[:1]          # дальше — только базовый прогон
        if variation_limit and len(variants) > variation_limit:
            variants = variants[:variation_limit]
        for label, command, code, empty in variants:
            ident = f"kr{index}-{label}"
            body = "" if empty else text
            stderr = err if code else ""
            row = _run(command, body, stderr, code, ident, root)
            report["runs"] += 1
            for reason in audit_row(row, body, stderr):
                record(reason, command, label)
            pub, channel = published_tokens(row, body, count)
            report["channels"][channel] = report["channels"].get(channel, 0) + 1
            report["raw_tokens"] += count(body)
            report["published_tokens"] += pub
            stats = report["by_plugin"].setdefault(
                plugin, {"runs": 0, "raw_tokens": 0, "published_tokens": 0,
                         "dead_ends": 0, "calls": 0})
            stats["runs"] += 1
            stats["raw_tokens"] += count(body)
            stats["published_tokens"] += pub
            stats["dead_ends"] += len(audit_row(row, body, stderr))
            if label == "base":
                stats["calls"] += calls
            if label in wrapper_labels and label != "base":
                wrapped_argv = _dispatch.unwrap_wrappers(
                    _dispatch.normalize_tokens(_dispatch.tokenize(command)))[0]
                wrapped_cls = _pyplugin.match(tuple(wrapped_argv))
                wrapped_plugin = (wrapped_cls.name if wrapped_cls is not None
                                  else "generic")
                if (plugin != "generic" and wrapped_plugin != plugin
                        and len(report["wrapper_mismatch"]) < 20):
                    report["wrapper_mismatch"].append(
                        {"variation": label, "cmd": command,
                         "expected": plugin, "got": wrapped_plugin})
    report["history"] = _estimate_history(report)
    return report


def _estimate_history(report: dict) -> dict:
    """Оценка экономии на всей истории по весам families из stats."""
    data = json.loads(STATS.read_text(encoding="utf-8"))
    from multi_cli.plugins import _dispatch, _pyplugin
    _pyplugin._ensure_loaded()
    total = saved = covered = 0
    per_family = []
    for family in data.get("families", []):
        tokens_value = int(family.get("tokens", 0) or 0)
        total += tokens_value
        name = str(family.get("family", ""))
        argv = _dispatch.normalize_tokens(_dispatch.tokenize(name))
        match_argv, _ = _dispatch.unwrap_wrappers(argv)
        cls = _pyplugin.match(tuple(match_argv))
        plugin = cls.name if cls is not None else "generic"
        stats = report["by_plugin"].get(plugin) or {}
        raw = stats.get("raw_tokens") or 0
        pub = stats.get("published_tokens") or 0
        rate = (1 - pub / raw) if raw else 0.0
        if stats.get("runs"):
            covered += tokens_value
            saved += tokens_value * rate
            per_family.append({"family": name, "plugin": plugin,
                               "tokens": tokens_value,
                               "saved_pct": round(rate * 100, 1)})
    per_family.sort(key=lambda f: -f["tokens"])
    return {
        "history_tokens": total,
        "covered_tokens": covered,
        "covered_pct": round(covered / total * 100, 1) if total else 0.0,
        "plugin_covered_pct": round(
            sum(f["tokens"] for f in per_family
                if f["plugin"] != "generic") / total * 100, 1) if total else 0.0,
        "saved_tokens": int(saved),
        "saved_pct": round(saved / total * 100, 1) if total else 0.0,
        "top_families": per_family[:15],
    }


# --- отчёт ----------------------------------------------------------------

def render(report: dict) -> str:
    raw = report["raw_tokens"]
    pub = report["published_tokens"]
    saved = 1 - pub / raw if raw else 0.0
    lines = [
        "# Реплей истории Kilo: тупики и экономия токенов",
        "",
        f"- источник команд: `{report['source']}` (выводы синтетические,",
        "  размеры — из истории);",
        f"- команд: **{report['commands']}**, прогонов: **{report['runs']}**",
        f"  (совпадение с плагином: {report['matched']}, generic: "
        f"{report['unmatched']});",
        f"- тупиков: **{sum(report['dead_ends'].values())}**",
        f"  ({', '.join(f'{k}={v}' for k, v in sorted(report['dead_ends'].items())) or 'нет'});",
        f"- экономия на прогоне: raw **{raw:,}** → published **{pub:,}**",
        f"  токенов, **−{saved * 100:.1f}%**;",
        f"- каналы: {', '.join(f'{k}={v}' for k, v in sorted(report['channels'].items()))}.",
        "",
        "## Оценка на всю историю",
        "",
    ]
    history = report.get("history") or {}
    if history:
        lines += [
            f"- токенов в истории: **{history['history_tokens']:,}**;",
            f"- семейств с замером: **{history['covered_pct']}%**",
            f"  ({history['covered_tokens']:,} токенов);",
            f"- из них покрыто именованными плагинами: "
            f"**{history.get('plugin_covered_pct', 0)}%**;",
            f"- расчётная экономия: **{history['saved_tokens']:,} токенов**",
            f"  (**{history['saved_pct']}%** всей истории).",
            "",
            "| family | plugin | токены | экономия |",
            "|---|---|---:|---:|",
        ]
        for row in history["top_families"]:
            lines.append(f"| `{row['family']}` | `{row['plugin']}` | "
                         f"{row['tokens']:,} | {row['saved_pct']}% |")
        lines.append("")
    lines += [
        "## Методика и ограничения",
        "",
        "- команды и размеры вывода — из `benchmark/kilo-history-stats.json`",
        "  (47 869 вызовов, 41 222 уникальных команды); сырых выводов в",
        "  репозитории нет, поэтому вывод синтезируется из реальных форм",
        "  (сэмплы ratchet + golden-кейсы) и масштабируется до среднего",
        "  размера вызова этой команды;",
        "- повторы строк получают уникальный суффикс — иначе dedup/preview",
        "  дали бы фиктивную экономию на синтетике;",
        "- published-канал: `view + hint`; без view и при выводе ≤1500 байт —",
        "  passthrough (стоит как raw); без view и при большем выводе агент",
        "  читает `stdout.path` — такой прогон считается по полной стоимости",
        "  raw, экономии нет;",
        "- вариации: `cd … &&`, `env`, `VAR=value`, `timeout`, `nohup`,",
        "  `nice`, `bash -c`, `/usr/bin/`, пайп, `2>&1`, `|| true`, падение",
        "  (exit 1 + stderr) и пустой вывод; полностью — для топ-2000 команд",
        "  по вызовам, остальные — базовым прогоном;",
        "- оценка на историю — доля экономии плагина × токены family;",
        "  это оценка порядка, а не аудит конкретных выводов.",
        "",
        "## Тупики (примеры)",
        "",
    ]
    if not report["examples"]:
        lines.append("Тупиков нет — каждая вариация оставляет агенту "
                     "содержимое, ответ или ссылку на оригинал.")
        lines.append("")
    else:
        for reason, items in sorted(report["examples"].items()):
            lines.append(f"### `{reason}` — {report['dead_ends'][reason]}")
            for item in items:
                lines.append(f"- `{item['variation']}`: `{item['cmd'][:160]}`")
            lines.append("")
    lines += ["## Экономия по плагинам", "",
              "| plugin | прогонов | raw | published | экономия | тупики |",
              "|---|---:|---:|---:|---:|---:|"]
    rows = sorted(report["by_plugin"].items(),
                  key=lambda kv: -kv[1]["raw_tokens"])
    for name, stats in rows:
        raw_value = stats["raw_tokens"]
        rate = (1 - stats["published_tokens"] / raw_value) * 100 if raw_value else 0
        lines.append(f"| `{name}` | {stats['runs']} | {raw_value:,} | "
                     f"{stats['published_tokens']:,} | {rate:.1f}% | "
                     f"{stats['dead_ends']} |")
    if report["wrapper_mismatch"]:
        lines += ["", "## Расхождение обёрток", "",
                  "Обёрнутая команда сматчилась другим плагином:", ""]
        for item in report["wrapper_mismatch"]:
            lines.append(f"- `{item['variation']}`: `{item['cmd'][:120]}` → "
                         f"{item['got']} (ожидалось {item['expected']})")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0,
                        help="сколько команд из истории брать (0 — все)")
    parser.add_argument("--variation-limit", type=int, default=0,
                        help="сколько вариаций на команду (0 — все)")
    parser.add_argument("--variation-commands", type=int, default=2000,
                        help="сколько команд прогонять со всеми вариациями")
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--md", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    report = replay(limit=args.limit, variation_limit=args.variation_limit,
                    variation_commands=args.variation_commands)
    text = render(report)
    if not args.quiet:
        print(text)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    if args.md:
        args.md.write_text(text + "\n", encoding="utf-8")
    return 1 if sum(report["dead_ends"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())

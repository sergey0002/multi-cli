#!/usr/bin/env python3
"""audit_plugins.py — строгий аудит встроенных плагинов по конституции.

Проверяет каждый класс из ``_pyplugin.PLUGINS`` по правилам 6.17–6.36 и
новому правилу «ссылка на вывод — только по необходимости» (6.37):

* ``answers`` объявлен и входит в закрытый список 6.18 (ошибка);
* ``answers`` объявлен, но ``transform`` не вызывает ``doc.answer(...)`` —
  плагин попадёт в ``skipped_no_answer`` (ошибка);
* ``caption`` — ASCII, ≤ 80 символов (6.35);
* ``on_empty`` — явная политика (6.34), по умолчанию ``warn`` (инфо);
* ``original`` — по умолчанию ``never`` (6.28);
* ``hint``/``hint_ok`` не рекламируют ``stdout.path``/``view.path``, если
  ответ самодостаточен (6.37);
* плагин не выполняет I/O и не использует время/случайность (6.29);
* golden-файл покрывает плагин и содержит ≥ 2 форм вывода (6.33);
* golden содержит ``answers``/``expect_answer`` (6.25).

Режим ``--strict`` возвращает 1 при любых ошибках (для CI после исправлений).
По умолчанию — отчёт и 0.
"""
from __future__ import annotations

import argparse
import glob
import inspect
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:          # прямой запуск из scripts/
    sys.path.insert(0, str(ROOT))
GOLDEN = ROOT / "tests" / "golden" / "manifests"

ANSWERS_CLOSED = {
    "verdict_failures", "change_set", "history", "locations",
    "inventory", "script_result",
    "ref_list", "push_result", "commit_result", "http_result",   # D3
}
ANSWER_EXEMPT = {"read/cat", "read/head", "read/tail", "read/sed", "read/nl",
                 "gh/api",          # D4: content delivery / generic JSON
                 # D4 (расширение): search/* отдаёт совпадения с группами
                 # (byte-range groups) — это content delivery, answer-only
                 # обрезал бы совпадения.
                 "search/grep", "search/rg", "search/find", "search/ls",
                 "search/tree",
                 # content/list delivery: digest — форма ответа (план 26)
                 "git/grep", "git/ls-files"}
# 6.18: slug определяется доменом (префиксом имени плагина).
SLUG_DOMAINS = {
    "verdict_failures": ("test/", "lint/", "build/", "pkg/"),
    "change_set": ("git/status", "git/diff", "git/add", "git/stash"),
    "history": ("git/log", "git/show", "git/blame"),
    "locations": ("search/", "read/"),
    "inventory": ("sys/", "docker/", "gh/"),
    "ref_list": ("git/branch", "git/remote"),
    "push_result": ("git/push",),
    "commit_result": ("git/commit",),
    "http_result": ("build/curl",),
    "script_result": ("script/", "php"),
}
# Явные исключения из домена (6.18 + D4): content/list delivery и
# инвентаризирующие листеры, чей slug не совпадает с доменом.
SLUG_EXCEPTIONS = {
    "search/ls-la": "inventory",
    "pkg/npm-ls": "inventory",       # список пакетов, а не verdict
    "read/cat": None, "read/head": None, "read/nl": None,
    "read/sed": None, "read/tail": None,
    "gh/api": None,
    "git/grep": None, "git/ls-files": None,
}


def expected_answers(name: str):
    """Ожидаемый slug по 6.18 (None — answers не объявляется)."""
    if name in SLUG_EXCEPTIONS:
        return SLUG_EXCEPTIONS[name]
    for slug, prefixes in SLUG_DOMAINS.items():
        if name in prefixes:               # точные имена приоритетнее домена
            return slug
    for slug, prefixes in SLUG_DOMAINS.items():
        if any(name.startswith(p) for p in prefixes):
            return slug
    return None
PATH_WORDS = re.compile(r"stdout[._]path|stderr[._]path|view[._]path", re.I)
IO_WORDS = re.compile(r"\bopen\s*\(|\bPath\s*\(|\bsocket\b|\brequests\b"
                      r"|\btime\.|\brandom\.|\bdatetime\b|\bprint\s*\("
                      r"|\bsubprocess\b|\burllib\b|\buuid\b|\bhash\s*\("
                      r"|\beval\s*\(|\bexec\s*\(|\bos\.|\bsys\.")


def _plugins():
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    return sorted(_pyplugin.PLUGINS.values(), key=lambda cls: cls.name)


def _golden_cases(name: str) -> list[dict]:
    path = GOLDEN / (name.replace("/", "__") + ".json")
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("cases") or []


def _source(cls) -> str:
    try:
        return inspect.getsource(cls)
    except (OSError, TypeError):
        return ""


def audit(entries=None) -> list[dict]:
    """Вернуть список найденных проблем (плагин, правило, severity, сообщение)."""
    problems: list[dict] = []
    for cls in entries or _plugins():
        name = cls.name
        src = _source(cls)

        answers = getattr(cls, "answers", None)
        exempt = name in ANSWER_EXEMPT
        if not answers and exempt:
            problems.append({"plugin": name, "rule": "6.17 answers",
                             "severity": "info",
                             "message": "answers: none — content delivery (D4)"})
        elif not answers:
            problems.append({"plugin": name, "rule": "6.17 answers",
                             "severity": "error",
                             "message": "answers не объявлен"})
        elif answers not in ANSWERS_CLOSED:
            problems.append({"plugin": name, "rule": "6.18 answers",
                             "severity": "error",
                             "message": f"неизвестный answers: {answers!r}"})
        else:
            expected = expected_answers(name)
            if expected is not None and answers != expected:
                problems.append({"plugin": name, "rule": "6.18 domain",
                                 "severity": "error",
                                 "message": (f"answers={answers!r} не соответствует "
                                             f"домену 6.18 (ожидается {expected!r})")})
            # 6.19: ответ строит движок (_answers.build) либо сам transform.
            from multi_cli.plugins import _answers
            if ".answer(" not in src and answers not in _answers._BUILDERS:
                problems.append({"plugin": name, "rule": "6.19 answer()",
                                 "severity": "error",
                                 "message": "answers объявлен, но ответ никто не строит"})

        caption = getattr(cls, "caption", None)
        if not caption:
            problems.append({"plugin": name, "rule": "6.35 caption",
                             "severity": "warn", "message": "caption отсутствует"})
        elif not caption.isascii() or len(caption) > 80:
            problems.append({"plugin": name, "rule": "6.35 caption",
                             "severity": "error",
                             "message": f"caption не ASCII/длиннее 80: {caption!r}"})
        elif re.search(r"\b(do not|re-run|rerun)\b", caption, re.I):
            problems.append({"plugin": name, "rule": "6.35 caption-directive",
                             "severity": "warn",
                             "message": f"caption с императивом: {caption!r}"})

        on_empty = getattr(cls, "on_empty", None)
        if on_empty is None:
            problems.append({"plugin": name, "rule": "6.34 on_empty",
                             "severity": "info",
                             "message": "политика не задана явно (default warn)"})

        original = getattr(cls, "original", None)
        if original not in (None, "never"):
            problems.append({"plugin": name, "rule": "6.28 original",
                             "severity": "info",
                             "message": f"явная политика original: {original!r}"})

        hint = getattr(cls, "hint", None) or ""
        hint_ok = getattr(cls, "hint_ok", None) or ""
        # 6.37: путь допустим в подсказке провала; недопустим — в успехе
        # (hint_ok) и в единственном hint, который публикуется при успехе.
        if PATH_WORDS.search(hint_ok) or (PATH_WORDS.search(hint) and not hint_ok):
            problems.append({"plugin": name, "rule": "6.37 hint-link",
                             "severity": "warn",
                             "message": "hint/hint_ok рекламирует путь к выводу"})
        for label, text in (("hint", hint), ("hint_ok", hint_ok)):
            if text and (not text.isascii() or len(text) > 200):
                problems.append({"plugin": name, "rule": "8.4 hint-ASCII",
                                 "severity": "error",
                                 "message": f"{label}: не ASCII или длиннее 200"})
            if text and re.search(r"do NOT|Re-run|SKIP\b", text):
                problems.append({"plugin": name, "rule": "4.18 hint-directive",
                                 "severity": "error",
                                 "message": f"{label}: императив вместо справки"})

        try:
            module_src = Path(inspect.getfile(cls)).read_text(encoding="utf-8")
        except (OSError, TypeError):
            module_src = src
        if IO_WORDS.search(module_src):
            problems.append({"plugin": name, "rule": "6.29 io",
                             "severity": "error",
                             "message": "в плагине найден I/O/время/случайность"})

        cases = _golden_cases(name)
        if not cases:
            problems.append({"plugin": name, "rule": "6.33 golden",
                             "severity": "error", "message": "golden-файл отсутствует"})
        elif len(cases) < 2:
            problems.append({"plugin": name, "rule": "6.33 golden",
                             "severity": "warn",
                             "message": f"golden покрывает {len(cases)} форму (нужно ≥2)"})
        if cases and not exempt and not any(
                case.get("expect_answer") or case.get("expect_verdict")
                for case in cases):
            problems.append({"plugin": name, "rule": "6.25 expect_answer",
                             "severity": "error",
                             "message": "golden не содержит non-null expect_answer/expect_verdict"})
        # 6.20: ответ достаточен — провал объяснён, пустота явная (6.21).
        # Ответ или digest: для content-плагинов digest компактнее ответа,
        # а verdict всё равно попадает в processing.verdict.
        for case in cases:
            exit_ = int(case.get("exit", 0) or 0)
            view = (case.get("view") or "").strip()
            answer = case.get("expect_answer") or ""
            # Короткий stderr инлайнится в compact-проекцию (`stderr.text`,
            # row.inline_max_bytes) — причина провала видна без view.
            src = (case.get("input") or "") + (case.get("stderr") or "")
            inline_ok = len(src.encode("utf-8", errors="replace")) <= 200
            if (exit_ != 0 and not view and not inline_ok
                    and "verdict: failed" not in answer):
                problems.append({"plugin": name, "rule": "6.20 sufficiency",
                                 "severity": "error",
                                 "message": f"провал без причины: {case['name']}"})
            if (exit_ == 0 and not view
                    and not (case.get("hint") or "").strip()):
                problems.append({"plugin": name, "rule": "6.20 sufficiency",
                                 "severity": "error",
                                 "message": f"пустой вывод без hint: {case['name']}"})

        if not getattr(cls, "tests", None):
            problems.append({"plugin": name, "rule": "6.25 tests-attr",
                             "severity": "info",
                             "message": "атрибут tests отсутствует (golden внешний)"})

        domain = name.split("/", 1)[0]
        if domain in {"test", "lint", "build", "pkg"} and not getattr(
                cls, "handles_failure", False):
            problems.append({"plugin": name, "rule": "handles_failure",
                             "severity": "info",
                             "message": "critical recovery не отключён (handles_failure=False)"})
    if entries is None:
        # 6.8: ratchet и golden-каталог обязаны совпадать с реестром в обе стороны.
        try:
            ratchet = json.loads((ROOT / "tests" / "ratchet_known_plugins.json").read_text(encoding="utf-8"))
            ratchet_names = set(ratchet) - {"git/_parent"} if isinstance(ratchet, list) else set()
        except (OSError, json.JSONDecodeError):
            ratchet_names = set()
        plugin_names = {c.name for c in _plugins()}
        if ratchet_names and ratchet_names != plugin_names:
            problems.append({"plugin": "-", "rule": "6.8 ratchet", "severity": "error",
                             "message": f"ratchet расходится с реестром: "
                                        f"only-ratchet={sorted(ratchet_names - plugin_names)} "
                                        f"only-plugins={sorted(plugin_names - ratchet_names)}"})
        golden_names = set()
        golden_dir = ROOT / "tests" / "golden" / "manifests"
        if golden_dir.is_dir():
            for gp in golden_dir.glob("*.json"):
                try:
                    golden_names.add(json.loads(gp.read_text(encoding="utf-8")).get("manifest"))
                except (OSError, json.JSONDecodeError):
                    continue
        golden_names.discard(None)
        if golden_names - {"git/_parent"} != plugin_names:
            problems.append({"plugin": "-", "rule": "6.8 golden-catalog", "severity": "error",
                             "message": f"golden расходится с реестром: "
                                        f"only-golden={sorted(golden_names - plugin_names - {'git/_parent'})} "
                                        f"only-plugins={sorted(plugin_names - golden_names)}"})
    if entries is None:
        # 6.8: ratchet и golden-каталог обязаны совпадать с реестром в обе стороны.
        try:
            ratchet = json.loads((ROOT / "tests" / "ratchet_known_plugins.json").read_text(encoding="utf-8"))
            ratchet_names = set(ratchet) - {"git/_parent"} if isinstance(ratchet, list) else set()
        except (OSError, json.JSONDecodeError):
            ratchet_names = set()
        plugin_names = {c.name for c in _plugins()}
        if ratchet_names and ratchet_names != plugin_names:
            problems.append({"plugin": "-", "rule": "6.8 ratchet", "severity": "error",
                             "message": f"ratchet расходится с реестром: "
                                        f"only-ratchet={sorted(ratchet_names - plugin_names)} "
                                        f"only-plugins={sorted(plugin_names - ratchet_names)}"})
        golden_names = set()
        golden_dir = ROOT / "tests" / "golden" / "manifests"
        if golden_dir.is_dir():
            for gp in golden_dir.glob("*.json"):
                try:
                    golden_names.add(json.loads(gp.read_text(encoding="utf-8")).get("manifest"))
                except (OSError, json.JSONDecodeError):
                    continue
        golden_names.discard(None)
        if golden_names - {"git/_parent"} != plugin_names:
            problems.append({"plugin": "-", "rule": "6.8 golden-catalog", "severity": "error",
                             "message": f"golden расходится с реестром: "
                                        f"only-golden={sorted(golden_names - plugin_names - {'git/_parent'})} "
                                        f"only-plugins={sorted(plugin_names - golden_names)}"})
    return problems


def render(problems: list[dict], entries=None) -> str:
    plugins = entries or _plugins()
    lines = [
        "# Аудит плагинов",
        "",
        "Сгенерировано: `python3 scripts/audit_plugins.py`. Правила — "
        "конституция 6.17–6.37.",
        "",
        f"Плагинов: **{len(plugins)}**; проблем: **{len(problems)}** "
        f"(ошибок: {sum(1 for p in problems if p['severity'] == 'error')}, "
        f"предупреждений: {sum(1 for p in problems if p['severity'] == 'warn')}, "
        f"инфо: {sum(1 for p in problems if p['severity'] == 'info')}).",
        "",
        "## Сводка по правилам",
        "",
        "| Правило | Ошибок | Предупреждений | Инфо |",
        "|---|---:|---:|---:|",
    ]
    rules = sorted({p["rule"] for p in problems})
    for rule in rules:
        subset = [p for p in problems if p["rule"] == rule]
        lines.append(f"| `{rule}` | "
                     f"{sum(1 for p in subset if p['severity'] == 'error')} | "
                     f"{sum(1 for p in subset if p['severity'] == 'warn')} | "
                     f"{sum(1 for p in subset if p['severity'] == 'info')} |")
    lines += ["", "## Матрица плагинов", "",
              "| Плагин | answers | caption | on_empty | hint-link | golden |",
              "|---|---|---|---|---|---|"]
    by_plugin: dict[str, list[dict]] = {}
    for problem in problems:
        by_plugin.setdefault(problem["plugin"], []).append(problem)
    for cls in plugins:
        name = cls.name
        subset = by_plugin.get(name, [])
        def has(rule: str) -> str:
            return "✗" if any(p["rule"].startswith(rule) for p in subset) else "✓"
        answers = getattr(cls, "answers", None) or "—"
        caption = "✓" if getattr(cls, "caption", None) else "—"
        on_empty = "явная" if getattr(cls, "on_empty", None) not in (None, "warn") else "warn"
        link = "✗" if any(p["rule"] == "6.37 hint-link" for p in subset) else "✓"
        cases = len(_golden_cases(name))
        lines.append(f"| `{name}` | {answers} | {caption} | {on_empty} | {link} | {cases} |")
    lines += ["", "## Найденные проблемы", ""]
    for severity in ("error", "warn", "info"):
        subset = [p for p in problems if p["severity"] == severity]
        if not subset:
            continue
        lines += [f"### {severity}", ""]
        for problem in subset:
            lines.append(f"- `{problem['plugin']}` — **{problem['rule']}**: "
                         f"{problem['message']}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true",
                        help="код 1 при любых ошибках")
    parser.add_argument("--json", action="store_true", help="вывод JSON")
    args = parser.parse_args(argv)
    problems = audit()
    if args.json:
        print(json.dumps(problems, ensure_ascii=False, indent=2))
    else:
        print(render(problems))
    if args.strict and any(p["severity"] == "error" for p in problems):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

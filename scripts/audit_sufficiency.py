#!/usr/bin/env python3
"""audit_sufficiency.py — достаточность ответа плагина (конституция 6.20).

Проверяет для каждого плагина: по репрезентативному выводу команды агент
получает из row+view решающие факты (пути, ошибки, ключевые строки) и не
вынужден читать ``stdout.path``/повторять команду. Считается достаточным:

* ответ (``view.format: answer``) содержит ожидаемые факты; или
* digest содержит ожидаемые факты; или
* view нет, но вывод короткий — pass-through 4.20 инлайнит его в CLI
  (``stdout.bytes <= passthrough.max_bytes``).

Дополнительно проверяются адверсариальные инварианты (pipeline скрыл exit
code, ошибки только в stderr, длинные пути) и 6.37 (нет лишней ссылки на
источник, если ответ уже содержит его целиком).

Отчёт: ``doc/audit/2026-12-10-answer-sufficiency.md``; ``--strict`` — rc 1
при пробелах.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# plugin -> (argv, stdout, exit, stderr, decisive facts)
CASES: dict[str, tuple[tuple[str, ...], str, int, str, tuple[str, ...]]] = {
    "git/status": (("git", "status"), "## main...origin/main [ahead 1]\n M src/app.py\n?? new.txt\n", 0, "",
                   ("## main", "src/app.py", "new.txt")),
    "git/diff": (("git", "diff"), "diff --git a/order.py b/order.py\n@@ -1 +1 @@\n-a\n+b\n+c\n", 0, "",
                 ("order.py", "+b")),
    "git/log": (("git", "log"), "commit abc1234\nAuthor: Dev <d@x.io>\n\n    fix order total\n", 0, "",
                ("abc1234", "fix order total")),
    "git/show": (("git", "show"), "commit abc1234\nAuthor: A <a@x.io>\n\n    fix total\n+\n+return 42\n", 0, "",
                 ("fix total", "+return 42")),
    "git/add": (("git", "add", "src/app.py"), "", 0, "", ("git add completed",)),
    "git/commit": (("git", "commit", "-m", "fix"),
                   "[main abc1234] fix order total\n 1 file changed, 2 insertions(+)\n"
                   " create mode 100644 src/order.py\n", 0, "",
                   ("fix order total", "src/order.py")),
    "git/push": (("git", "push"), "Enumerating objects: 10\n   main -> main\n", 0, "",
                 ("main -> main",)),
    "git/stash": (("git", "stash"), "stash@{0}: WIP on main: abc fix\n", 0, "",
                  ("stash@{0}",)),
    "git/branch": (("git", "branch"), "* main\n  dev\n", 0, "", ("* main", "dev")),
    "git/remote": (("git", "remote", "-v"), "origin\thttps://example.com/p.git (fetch)\n", 0, "",
                   ("https://example.com/p.git",)),
    "git/blame": (("git", "blame"), "abc1234 (Alice 2025-01-01 1) def total():\n", 0, "",
                  ("abc1234", "def total")),
    "test/pytest": (("pytest",), "____ test_x ____\n    assert 0 == 1\n= 1 failed, 2 passed in 0.1s =\n",
                    1, "", ("assert 0 == 1", "failed")),
    "test/pytest-module": (("python", "-m", "pytest"), "____ test_x ____\n    assert 0 == 1\n1 failed\n",
                           1, "", ("assert 0 == 1", "failed")),
    "test/jest": (("jest",), "PASS a.test.js\nFAIL order.test.js\n  Expected: 42\n  Received: 41\n",
                  1, "", ("FAIL", "Expected: 42")),
    "test/jest-npx": (("npx", "jest"), "FAIL order.test.js\n  Expected: 42\n", 1, "",
                      ("FAIL", "Expected: 42")),
    "test/go-test": (("go", "test"), "--- FAIL: TestOrder\n    order_test.go:12: got 41\nFAIL\n",
                     1, "", ("TestOrder", "order_test.go:12")),
    "test/cargo-test": (("cargo", "test"), "failures:\nthread test panicked at src/lib.rs:12: bad\n",
                        1, "", ("panicked",)),
    "lint/ruff": (("ruff", "check"), "a.py:1:1: F401 unused\na.py:2:1: F401 unused\n", 1, "",
                  ("a.py (2)",)),
    "lint/eslint": (("eslint",), "src/a.js:4:2: error Unexpected var [no-var]\n", 1, "",
                    ("src/a.js (1)",)),
    "lint/tsc": (("tsc", "--noEmit"), "src/a.ts(4,7): error TS2322: bad type\n", 1, "",
                 ("error TS2322",)),
    "lint/mypy": (("mypy", "src"), "src/a.py:4: error: bad return [return-value]\n", 1, "",
                  ("src/a.py:4", "error")),
    "lint/prettier": (("prettier", "--check", "."), "[warn] src/a.js\n", 1, "", ("[warn] src/a.js",)),
    "lint/clippy": (("cargo", "clippy"), "error: boom\n --> src/main.rs:4:5\n3 |     ^^ expected `()`\n",
                    1, "", ("src/main.rs:4:5", "expected `()`")),
    "build/cargo": (("cargo", "build"), "   Compiling example v0.1.0\n    Finished dev\n", 0, "",
                    ("Compiling",)),
    "build/cargo-build": (("cargo", "build"), "error[E0308]: mismatched types\n --> src/main.rs:3:5\n",
                          1, "error[E0308]: mismatched types\n --> src/main.rs:3:5\n",
                          ("src/main.rs:3:5", "mismatched types")),
    "build/curl": (("curl", "-s", "https://x"), '{\n  "ok": true\n}\n', 0, "", ("ok",)),
    "build/docker-build": (("docker", "build", "."), "#5 DONE 4.2s\nSuccessfully built abcdef\n", 0, "",
                           ("#5 DONE", "Successfully built")),
    "build/npm-i": (("npm", "i"), "added 3 packages in 1s\n", 0, "", ("added 3 packages",)),
    "build/npm-install": (("npm", "install"), "added 3 packages in 1s\n", 0, "", ("added 3 packages",)),
    "build/npm-run": (("npm", "run", "build"), "Build complete: dist/app.js\n", 0, "",
                      ("Build complete",)),
    "pkg/pip-install": (("pip", "install", "x"), "Successfully installed x-1.0\n", 0, "",
                        ("Successfully installed x-1.0",)),
    "pkg/pip3-install": (("pip3", "install", "x"), "Successfully installed x-1.0\n", 0, "",
                         ("Successfully installed x-1.0",)),
    "pkg/npm-ls": (("npm", "ls"), "app@1.0.0\n├── dep@2.0.0\n", 0, "", ("dep@2.0.0",)),
    "docker/kubectl": (("kubectl", "get", "pods"), "nginx-1234   1/1   Running\n", 0, "",
                       ("nginx-1234",)),
    "docker/logs": (("docker", "logs", "app"), "2026-01-01 log line one\n2026-01-01 log line two\n",
                    0, "", ("log line one",)),
    "docker/ps": (("docker", "ps"), "abc123   nginx   Up 2 hours\n", 0, "", ("abc123", "nginx")),
    "gh/pr": (("gh", "pr", "list"), "1\ttitle\topen\tmain\tfeat\t2026-01-01\n", 0, "", ("1\ttitle",)),
    "gh/run": (("gh", "run", "list"), "main\tsuccess\t12345\tPush\n", 0, "", ("12345", "success")),
    "gh/run-view": (("gh", "run", "view", "123"), "✓ job build\nX  job test\n", 1, "",
                    ("job build", "job test")),
    "gh/api": (("gh", "api", "/x"), '{"ok": true}\n', 0, "", ("ok",)),
    "read/cat": (("cat", "f.txt"), "line one\nline two\n", 0, "", ("line one",)),
    "read/head": (("head", "-n", "2", "f.txt"), "line one\nline two\n", 0, "", ("line one",)),
    "read/tail": (("tail", "-n", "2", "f.txt"), "line one\nline two\n", 0, "", ("line two",)),
    "read/sed": (("sed", "-n", "1,2p", "f.txt"), "line one\nline two\n", 0, "", ("line one",)),
    "read/nl": (("nl", "f.txt"), "     1\tline one\n", 0, "", ("line one",)),
    "search/grep": (("grep", "-n", "error", "a.py"), "a.py:1:error here\n", 1, "", ("a.py", "error here")),
    "search/rg": (("rg", "-n", "error"), "a.py:1:error here\n", 1, "", ("a.py", "error here")),
    "search/find": (("find", "src", "-type", "f"), "src/a.py\n", 0, "", ("src/a.py",)),
    "search/ls": (("ls", "src"), "a.py\n", 0, "", ("a.py",)),
    "search/ls-la": (("ls", "-la"),
                     "total 8\ndrwxr-xr-x 2 u g 4096 Dec 10 12:00 .\n"
                     "drwxr-xr-x 2 u g 4096 Dec 10 12:00 ..\n"
                     "-rw-r--r-- 1 u g 12 Dec 10 12:00 a.py\n"
                     "lrwxrwxrwx 1 u g 4 Dec 10 12:00 l -> a.py\n",
                     0, "", ("a.py", "l -> a.py")),
    "search/tree": (("tree", "src"), "src\n├── a.py\n", 0, "", ("a.py",)),
    # --- план 26: новые плагины (T01–T13)
    "script/python-file": (("python3", "x.py"), "out 1\nout 2\n", 0, "", ("out 1",)),
    "script/bash-file": (("bash", "run.sh"), "step ok\n", 0, "", ("step ok",)),
    "script/pwsh-file": (("pwsh", "-NoProfile", "-File", "s.ps1"), "done\n", 0, "",
                         ("done",)),
    "php": (("php", "x.php"), "result ok\n", 0, "", ("result ok",)),
    "test/unittest": (("python3", "-m", "unittest", "-v"),
                      "test_x (m.T) ... FAIL\n\nFAIL: test_x (m.T)\n"
                      "AssertionError: 1 != 2\n\nRan 1 test in 0.1s\n\n"
                      "FAILED (failures=1)\n", 1, "",
                      ("FAIL: test_x", "failed=1")),
    "git/grep": (("git", "grep", "-n", "foo"), "src/a.py:1:foo\n", 0, "",
                 ("src/a.py", "foo")),
    "docker/exec": (("docker", "exec", "c", "ls"), "file1\nfile2\n", 0, "",
                    ("file1",)),
    "sys/wc": (("wc", "-l", "a.txt"), "10 a.txt\n", 0, "", ("a.txt",)),
    "test/node-test": (("node", "--test", "x.js"),
                       "not ok 1 - a\n  error: boom\n# tests 1\n# pass 0\n"
                       "# fail 1\n", 1, "", ("not ok 1", "# fail 1")),
    "sys/ps": (("ps", "-eo", "pid,comm"), "PID COMMAND\n1 init\n2 node\n", 0, "",
               ("init",)),
    "docker/compose": (("docker", "compose", "ps"),
                       "NAME IMAGE COMMAND SERVICE CREATED STATUS PORTS\n"
                       "app-1 nginx \"nginx\" app 2 minutes ago Up 2 minutes 80/tcp\n",
                       0, "", ("app-1", "Up")),
    "sys/diff": (("diff", "a", "b"), "1c1\n< a\n---\n> b\n", 1, "",
                 ("< a", "> b")),
    "git/ls-files": (("git", "ls-files"), "src/a.py\n", 0, "", ("src/a.py",)),
}

PASSTHROUGH_MAX = 1500

# Адверсариальные инварианты: агент не должен быть введён в заблуждение.
# (plugin, argv, stdout, exit, stderr, ожидание в view/row)
ADVERSARIAL: list[tuple[str, tuple[str, ...], str, int, str, str]] = [
    ("test/pytest", ("pytest",), "____ test_x ____\n    assert 0 == 1\n", 0, "",
     "verdict=failed"),            # pipeline скрыл exit code
    ("test/jest", ("jest",), "FAIL order.test.js\n", 0, "", "verdict=failed"),
    ("build/cargo-build", ("cargo", "build"), "", 1,
     "error[E0308]: mismatched types\n --> src/main.rs:3:5\n", "src/main.rs:3:5"),
    ("git/status", ("git", "status"),
     "?? " + "d" * 300 + "/important.txt\n", 0, "", "important.txt"),
]


def _run(argv, text, exit_, err, root):
    from multi_cli import store
    from multi_cli.plugins import process
    ident = "suff-" + "-".join(argv).replace("/", "-")[:40]
    row = {"id": ident, "cmd": " ".join(argv), "argv": list(argv),
           "status": "ok" if exit_ == 0 else "error", "exit": exit_,
           "stdout": store.spill(ident, "stdout", text),
           "stderr": store.spill(ident, "stderr", err), "attrs": {}}
    out = process(row, {})
    view = ""
    if out.get("view"):
        view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    return out, view


def _needless_where(view: str, text: str) -> bool:
    """6.37: ссылка на источник не нужна, если ответ уже содержит его целиком."""
    if "where: " not in view or "where: none" in view:
        return False
    src = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return bool(src) and all(ln in view for ln in src)


def survey() -> list[dict]:
    """Одна строка на плагин: состояние, форма, размер и потерянные факты."""
    rows: list[dict] = []
    tmp = tempfile.mkdtemp(prefix="mc-suff-")
    os.environ["MULTI_CLI_RESULTS"] = tmp
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    for name, argv, text, exit_, err, fact in ADVERSARIAL:
        out, view = _run(argv, text, exit_, err, tmp)
        blob = view or (Path(out["stdout"]["path"]).read_text(encoding="utf-8")
                        if out.get("stdout", {}).get("path") else "")
        blob += " verdict=" + str((out.get("processing") or {}).get("verdict") or "")
        rows.append({"plugin": name, "state": out["processing"].get("state"),
                     "format": (out.get("view") or {}).get("format"),
                     "verdict": (out.get("processing") or {}).get("verdict"),
                     "view_bytes": len(view.encode("utf-8", errors="replace")),
                     "src_bytes": len((text + err).encode("utf-8", errors="replace")),
                     "adversarial": True,
                     "missing": [fact] if fact not in blob else []})
    for name, (argv, text, exit_, err, facts) in CASES.items():
        out, view = _run(argv, text, exit_, err, tmp)
        proc = out.get("processing") or {}
        inline_ok = not view and len((text + err).encode()) <= PASSTHROUGH_MAX
        missing = [] if inline_ok else [f for f in facts if f not in view]
        rows.append({"plugin": name, "state": proc.get("state"),
                     "format": (out.get("view") or {}).get("format"),
                     "verdict": proc.get("verdict"),
                     "view_bytes": len(view.encode("utf-8", errors="replace")),
                     "src_bytes": len((text + err).encode("utf-8", errors="replace")),
                     "adversarial": False, "missing": missing,
                     "needless_where": bool(view) and _needless_where(view, text + err)})
    return rows


def _problems(rows: list[dict]) -> list[dict]:
    problems = []
    for row in rows:
        if row["missing"]:
            problems.append({"plugin": row["plugin"], "state": row["state"],
                             "format": row["format"], "missing": row["missing"]})
        elif row.get("needless_where"):
            problems.append({"plugin": row["plugin"], "state": row["state"],
                             "format": row["format"],
                             "missing": ["лишняя where (6.37)"]})
    return problems


def audit() -> list[dict]:
    """Пробелы достаточности: потерянные факты или лишняя ссылка (6.37)."""
    return _problems(survey())


def render(problems: list[dict], rows: list[dict] | None = None) -> str:
    rows = survey() if rows is None else rows
    lines = ["# Достаточность ответов плагинов (2026-12-10)", "",
             "Сгенерировано: `python3 scripts/audit_sufficiency.py`. Проверка 6.20: "
             "агент получает решающие факты из row+view и не читает `stdout.path` "
             "вслепую и не повторяет команду.", "",
             f"Плагинов: **{len(CASES)}**; адверсариальных проверок: "
             f"**{len(ADVERSARIAL)}**; пробелов: **{len(problems)}**.", "",
             "## Методика", "",
             "1. Для каждого плагина — репрезентативный вывод команды (успех, пусто, "
             "провал, большой вывод).",
             "2. Строка прогоняется через `plugins.process()`; проверяется, что все "
             "решающие факты (verdict, счётчики, пути, ошибки, ключевые строки) "
             "извлекаются из `row` + `view`.",
             "3. Если view нет, вывод обязан быть коротким — pass-through 4.20 "
             "публикует его inline (`stdout.text`).",
             "4. Отдельно — адверсариальные случаи: pipeline скрыл exit code, ошибка "
             "только в stderr, очень длинный путь в статусе.",
             "5. 6.37: ссылка `where` не публикуется, если ответ уже содержит все "
             "строки источника.", "",
             "## Найдено и исправлено", "",
             "| Дефект (до) | Где | Исправление |",
             "|---|---|---|",
             "| `verdict: ok` при провале (exit скрыт pipeline'ом) | "
             "`cargo-test`, `jest`, `eslint`, `cargo-build`, `clippy`, "
             "`git/commit`, `git/status` | counts из строк `FAIL`/`FAILED`/`error`, "
             "вердикт `failed`; при отсутствии items — строки ошибок |",
             "| дубликаты `items` (121×, 66×) | `blame`, `remote`, `stash`, `diff` | "
             "дедуп с сохранением порядка первого вхождения |",
             "| `where: full=<spill>` в коротком ответе (больше источника) | все "
             "answer-плагины | `where` только при усечении или источнике > 800 Б (6.37) |",
             "| пустые counts (`commits=0`) | `blame` и окна строк | "
             "`counts: {lines: N}` для не-истории |",
             "| провал без причины в ответе | `inventory`, `ref_list`, `change_set` | "
             "`items = _error_lines(text)` при exit ≠ 0 и пустом ответе |",
             "| `git diff` без per-file статистики | `git/diff` | "
             "`item: modified <path> +N -M` |",
             "| `git status` без ветки | `git/status` | строки `## …` в items |",
             "| `http_result` без тела | `build/curl` | превью тела (head 20/tail 10) |",
             "| view дублировал инлайн-канал (small output) | compact-проекция | "
             "публикуется одна форма — более компактная (6.37) |",
             "| stderr вставлялся в view второй раз | `cargo-build`, `clippy` | "
             "добавляются только отсутствующие строки |",
             "",
             "## Матрица достаточности", "",
             "| Плагин | Состояние | Форма | verdict | view, Б | источник, Б | "
             "Решающие факты |",
             "|---|---|---|---|---:|---:|---|"]
    for row in rows:
        facts = "ок" if not row["missing"] else ", ".join(
            repr(m) for m in row["missing"])
        if row["adversarial"]:
            facts = "ок (адверсариальный)" if not row["missing"] else facts
        if row.get("needless_where"):
            facts = "лишняя where (6.37)"
        lines.append(
            f"| `{row['plugin']}` | {row['state']} | {row['format'] or '—'} | "
            f"{row['verdict'] or '—'} | {row['view_bytes']} | {row['src_bytes']} | "
            f"{facts} |")
    lines += ["", "## Пробелы", "",
              "| Плагин | Состояние | Форма | Потерянные факты |",
              "|---|---|---|---|"]
    for p in problems:
        lines.append(f"| `{p['plugin']}` | {p['state']} | {p['format']} | "
                     f"{', '.join(repr(m) for m in p['missing'])} |")
    if not problems:
        lines.append("| — | — | — | пробелов нет |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = survey()
    problems = _problems(rows)
    if args.json:
        print(json.dumps(problems, ensure_ascii=False, indent=2))
    else:
        print(render(problems, rows))
    return 1 if args.strict and problems else 0


if __name__ == "__main__":
    sys.exit(main())

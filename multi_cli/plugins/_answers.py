"""_answers.py — канонические ответы плагинов (конституция 6.17–6.26).

Плагин объявляет ``answers`` (slug из 6.18), а движок вызывает :func:`build`
после ``transform``. Ответ строится по ``raw_text``/``stderr_text`` (не по
digest), поэтому усечение digest не влияет на счётчики.

Принцип достаточности (6.20): ответ содержит все факты, меняющие решение
агента — verdict, счётчики, падения/ошибки и указатель на полные данные.
Если ответ построить нельзя (неоднозначный формат), строитель возвращает
``False``: ``verdict`` остаётся ``None``, и движок публикует
``skipped_no_answer`` (6.24). Никакого I/O, времени и случайности — только
regex по уже полученному тексту.
"""
from __future__ import annotations

import re

from ._doc import OutputDoc

SLUGS = frozenset({
    "verdict_failures", "change_set", "history", "ref_list", "push_result",
    "commit_result", "locations", "inventory", "http_result",
    "script_result",
})

_ERROR_LINE_RX = re.compile(r"(?i)\b(error|fatal|panic|exception|traceback)\b")
_PATH_LINE_RX = re.compile(r"^(.+?):(\d+):")
_NOISE_RX = re.compile(r"(?i)^(enumerating|counting|compressing|writing|"
                       r"remote:|resetting|checking out|receiving|resolving)")
# Строки, которые сами по себе объясняют провал (6.20).
_FAIL_LINE_RX = re.compile(
    r"(?i)(^error\b|^fatal\b|^panic\b|^traceback|^exception|"
    r"\bcommand not found\b|\bcannot find module\b|\bbuild failed\b|"
    r"\btests? failed\b|\bfailed\b)")


def _raw(doc: OutputDoc) -> str:
    text = doc.raw_text or ""
    if doc.stderr_text:
        text += ("\n" if text else "") + doc.stderr_text
    return text


def _count(pattern: str, text: str, default: int = 0) -> int:
    match = re.search(pattern, text, re.MULTILINE)
    if not match:
        return default
    try:
        return int(match.group(1))
    except (IndexError, ValueError):
        return default


def _dedup(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _error_lines(text: str, limit: int = 200) -> list[str]:
    """Строки, объясняющие провал: ошибки инструмента и его диагностика."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or _NOISE_RX.match(stripped):
            continue
        if _FAIL_LINE_RX.search(stripped) or _ERROR_LINE_RX.search(stripped):
            out.append(stripped)
            if len(out) >= limit:
                break
    return _dedup(out)


def _items(text: str, patterns: tuple[str, ...], limit: int = 200) -> list[str]:
    rxs = [re.compile(p) for p in patterns]
    items: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped in items:
            continue
        if any(rx.search(line) or rx.search(stripped) for rx in rxs):
            items.append(stripped)
            if len(items) >= limit:
                break
    return _dedup(items)


def _where(doc: OutputDoc, errors: bool = False,
           truncated: bool = False) -> dict[str, str] | None:
    """Пути — только когда они нужны: усечение items или большой источник.

    Для короткого вывода ответ с абсолютными путями оказался бы больше
    источника и не опубликовался бы (6.23), поэтому пути добавляются только
    при реальной необходимости.
    """
    full = doc.settings.get("stdout_path", "")
    err = doc.settings.get("stderr_path", "")
    large = len((doc.raw_text or "")) > 800
    if not (truncated or large):
        return None
    if errors and err:
        return {"full": full, "errors": err}
    if full:
        return {"full": full}
    return None


def _head_tail(items: list[str], head: int = 100, tail: int = 20) -> list[str]:
    """Голова + хвост списка; усечение помечается явной строкой."""
    if len(items) <= head + tail:
        return items
    omitted = len(items) - head - tail
    return items[:head] + [f"... {omitted} lines omitted ..."] + items[-tail:]


def _finish(doc: OutputDoc, verdict: str, counts: dict[str, int],
            items: list[str] | None,
            where: dict[str, str] | None = None) -> None:
    truncated = bool(items) and any(" lines omitted " in it for it in items)
    if where is None:
        where = _where(doc, errors=verdict == "failed", truncated=truncated)
    doc.answer(verdict, counts, _dedup(items or []) or None, where)


def _verdict(doc: OutputDoc, failed: int, errors: int) -> str:
    if doc.status in ("error", "timeout") or doc.exit_code != 0 or failed or errors:
        return "failed"
    return "ok"


# --- verdict_failures (W1/W2) -------------------------------------------

def _failures(doc: OutputDoc, kind: str) -> bool:
    text = _raw(doc)
    passed = failed = skipped = errors = 0
    items: list[str] = []
    if kind in ("pytest", "pytest-module"):
        passed = _count(r"(\d+) passed", text)
        failed = _count(r"(\d+) failed", text)
        skipped = sum(_count(p, text) for p in (
            r"(\d+) skipped", r"(\d+) xfailed", r"(\d+) xpassed", r"(\d+) deselected"))
        errors = _count(r"(\d+) errors?", text)
        # Без итоговой строки (pipeline скрыл exit) падения видны по заголовкам
        # FAILURES/тестов — вердикт обязан быть failed.
        failed = failed or len(re.findall(r"^_{3,} .+ _{3,}$", text, re.M))
        errors = errors or len(re.findall(r"^ERROR ", text, re.M))
        items = _items(text, (r"^FAILED ", r"^ERROR ", r"^_{3,} .+ _{3,}$",
                              r"^\s*assert\b", r"^E\s", r"^\S+\.py:\d+:",
                              r"^=+ .*(failed|passed|error).* =+$"))
    elif kind in ("jest", "jest-npx"):
        passed = _count(r"(\d+) passed", text)
        failed = _count(r"(\d+) failed", text)
        skipped = _count(r"(\d+) skipped", text) + _count(r"(\d+) todo", text)
        errors = _count(r"(\d+) error", text)
        # Без итоговой строки counts берутся из FAIL/PASS-строк.
        failed = failed or len(re.findall(r"^\s*FAIL\s", text, re.M))
        passed = passed or len(re.findall(r"^\s*PASS\s", text, re.M))
        items = _items(text, (r"^\s*FAIL\s", r"^\s*●\s",
                              r"^\s*Expected:", r"^\s*Received:",
                              r"^Tests:", r"^Test Suites:"))
    elif kind == "go-test":
        passed = len(re.findall(r"^--- PASS:", text, re.M))
        failed = len(re.findall(r"^--- FAIL:", text, re.M))
        skipped = len(re.findall(r"^--- SKIP:", text, re.M))
        errors = _count(r"(\d+) build failed", text)
        items = _items(text, (r"^--- FAIL", r"^\s*--- FAIL", r"_test\.go:\d+:",
                              r"^FAIL\b", r"^# "))
    elif kind == "cargo-test":
        match = re.search(r"test result: \w+\. (\d+) passed; (\d+) failed"
                          r"(?:; (\d+) ignored)?", text)
        if match:
            passed = int(match.group(1))
            failed = int(match.group(2))
            skipped = int(match.group(3) or 0)
        failed = failed or len(re.findall(r"^test .* \.\.\. FAILED", text, re.M))
        failed = failed or len(re.findall(r"^failures:$", text, re.M))
        errors = len(re.findall(r"^error(?:\[|:)", text, re.M))
        items = _items(text, (r"^failures:", r"^---- ", r"^test .* \.\.\. FAILED",
                              r"panicked", r"^error"))
    elif kind in ("ruff", "eslint", "tsc", "mypy", "prettier", "clippy"):
        if kind == "ruff":
            # Группировка по файлу сохраняет все факты в компактном виде
            # (как бывший digest): ``<file> (<hits>)``.
            per_file: dict[str, int] = {}
            for line in text.splitlines():
                match = re.match(r"^(.+?):\d+:\d+:?", line)
                if match:
                    per_file[match.group(1)] = per_file.get(match.group(1), 0) + 1
            items = _head_tail([f"{name} ({count})"
                                for name, count in per_file.items()],
                               head=14, tail=5)
            errors = _count(r"Found (\d+) error", text) or sum(per_file.values())
            skipped = _count(r"Found (\d+) warning", text) + _count(r"(\d+) fixable", text)
        elif kind == "eslint":
            errors = _count(r"(\d+) errors?", text)
            skipped = _count(r"(\d+) warnings?", text)
            # Два формата: ``path:line:col: error …`` (одна строка) и
            # «путь отдельной строкой + ``line:col error``».
            per_file: dict[str, int] = {}
            current = ""
            for line in text.splitlines():
                stripped = line.strip()
                single = re.match(r"^(.+?):\d+:\d+:\s*(error|warning)", stripped)
                if single:
                    per_file[single.group(1)] = per_file.get(single.group(1), 0) + 1
                    continue
                if stripped and not stripped[0].isdigit() and (
                        "." in stripped and " " not in stripped):
                    current = stripped
                elif re.match(r"^\d+:\d+\s+error", stripped) and current:
                    per_file[current] = per_file.get(current, 0) + 1
            items = _head_tail([f"{name} ({count})"
                                for name, count in per_file.items()],
                               head=14, tail=5)
            errors = errors or sum(per_file.values())
        elif kind in ("tsc", "mypy"):
            errors = _count(r"Found (\d+) error", text) or len(
                [ln for ln in text.splitlines() if ": error" in ln])
            items = _items(text, (r"^.+?\(\d+,\d+\): error", r"^.+?:\d+: error"))
        elif kind == "prettier":
            errors = 0
            skipped = len(re.findall(r"^\[warn\]", text, re.M))
            items = _items(text, (r"^\[warn\]",))
        else:  # clippy
            errors = len(re.findall(r"^error(?:\[|:)", text, re.M))
            skipped = len(re.findall(r"^warning:", text, re.M))
            items = _items(text, (r"^error", r"^warning:", r"-->",
                                  r"expected ", r"^\s*\d*\|"))
        failed = errors
    elif kind == "unittest":
        ran = _count(r"Ran (\d+) tests?", text)
        failed = _count(r"failures=(\d+)", text)
        errors = _count(r"errors=(\d+)", text)
        skipped = _count(r"skipped=(\d+)", text)
        passed = max(ran - failed - errors - skipped, 0) if ran else 0
        if re.search(r"^OK\b", text, re.M) and not failed and not errors:
            passed = ran
        items = _items(text, (r"^FAIL:", r"^ERROR:", r"^Traceback",
                              r"^\s*File \"", r"^\s*AssertionError"))
    elif kind == "node-test":
        passed = (_count(r"# pass (\d+)", text)
                  or len(re.findall(r"^ok \d+", text, re.M)))
        failed = (_count(r"# fail (\d+)", text)
                  or len(re.findall(r"^not ok ", text, re.M)))
        skipped = (_count(r"# skipped (\d+)", text)
                   + _count(r"# todo (\d+)", text))
        errors = _count(r"# errored (\d+)", text)
        items = _items(text, (r"^not ok ", r"^\s+error:", r"^\s+stack:",
                              r"^\s+at "))
    else:  # cargo / npm / pip / docker build, npm run
        errors = len(re.findall(
            r"(?im)^(npm err!|npm error|err!|error:|error\[|fatal:|panic:|"
            r"traceback|exception|the command '.*' failed|build failed|"
            r"command not found|cannot find module)", text))
        skipped = len(re.findall(r"(?im)^warning[: ]", text))
        items = _items(text, (r"^npm err!", r"^npm error", r"^err!", r"^error",
                              r"^error\[", r"^fatal", r"^panic", r"^traceback",
                              r"command not found", r"cannot find module",
                              r"^\s*--> ", r"^\s*\d* \|", r"expected `",
                              r"^#\d+ (DONE|ERROR)",
                              r"^Successfully (built|installed)",
                              r"^added \d+ packages", r"^Build complete",
                              r"^Done in", r"^\+ \S+@"))
        failed = errors
    if not errors and not failed and doc.exit_code != 0:
        errors = failed = len(_error_lines(text))
    if not items and _verdict(doc, failed, errors) == "failed":
        items = _error_lines(text)          # причина провала — в ответе (6.20)
    _finish(doc, _verdict(doc, failed, errors),
            {"passed": passed, "failed": failed, "skipped": skipped, "errors": errors},
            items)
    return True


# --- git (W3/W4) ---------------------------------------------------------

def _change_set(doc: OutputDoc, kind: str) -> bool:
    text = _raw(doc)
    if kind.endswith("/stash") or kind == "stash":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                {"stashes": len(lines)}, _head_tail(lines))
        return True
    argv = list(doc.argv or ())
    if "--check" in argv:
        # git diff --check: whitespace-ошибки, exit 1 при наличии (T24).
        issues = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "failed" if doc.exit_code != 0 else "ok",
                {"issues": len(issues)}, _head_tail(issues) or None)
        return True
    if "--stat" in argv or "--numstat" in argv:
        # git diff --stat: счётчики по файлам + строки stat (T24).
        items = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                {"files": _count(r"(\d+) files? changed", text),
                 "insertions": _count(r"(\d+) insertions?\(\+\)", text),
                 "deletions": _count(r"(\d+) deletions?\(-\)", text)},
                _head_tail(items))
        return True
    counts = {"added": 0, "modified": 0, "deleted": 0, "untracked": 0}
    items: list[str] = []
    if kind.endswith("/status") or kind == "status":
        for line in text.splitlines():
            if line.startswith("## "):
                # Ветка и ahead/behind меняют решение (например, перед push).
                items.append(line.strip())
                continue
            if len(line) < 4:
                continue
            code, path = line[:2], line[3:]
            if code == "??":
                counts["untracked"] += 1
                items.append(f"untracked {path}")
            elif "A" in code:
                counts["added"] += 1
                items.append(f"added {path}")
            elif "D" in code:
                counts["deleted"] += 1
                items.append(f"deleted {path}")
            elif "M" in code:
                counts["modified"] += 1
                items.append(f"modified {path}")
        items = _head_tail(items)
    else:  # git diff
        current = None
        plus = minus = 0
        stat: list[tuple[str, int, int, str]] = []

        def flush(path: str | None, p: int, m: int, state: str) -> None:
            if not path:
                return
            counts[state] = counts.get(state, 0) + 1
            stat.append((path, p, m, state))

        for line in text.splitlines():
            if line.startswith("diff --git "):
                flush(current, plus, minus, "modified")
                current = line.split(" b/", 1)[-1]
                plus = minus = 0
            elif line.startswith("new file mode") and current:
                flush(current, 0, 0, "added")
                current = None
            elif line.startswith("deleted file mode") and current:
                flush(current, 0, 0, "deleted")
                current = None
            elif line.startswith("+") and not line.startswith("+++"):
                plus += 1
            elif line.startswith("-") and not line.startswith("---"):
                minus += 1
        flush(current, plus, minus, "modified")
        for path, p, m, state in stat:
            suffix = f" +{p} -{m}" if (p or m) else ""
            items.append(f"{state} {path}{suffix}")
        items = _head_tail(items)
        where = ({"full": doc.settings.get("stdout_path", "")}
                 if "diff --git" in text else None)
    if kind.endswith("/status") or kind == "status":
        where = None
    if not items and doc.exit_code != 0:
        items = _error_lines(text)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts, items, where)
    return True


def _history(doc: OutputDoc) -> bool:
    """items — ``<sha> <author> <subject>``; при diff — ещё и ``+/-`` строки.

    Автор и diff-строки сохраняются, чтобы ответ не терял факты, которые
    давал digest (6.19): иначе движок оставит digest.
    """
    text = _raw(doc)
    items: list[str] = []
    diff_lines: list[str] = []
    author = sha = subject = ""
    commits = 0
    argv = list(doc.argv or ())
    for position, token in enumerate(argv):
        if token == "-L" and position + 1 < len(argv):
            # git log -L A,B:FILE — диапазон обязателен в ответе (T24).
            items.append(f"range={argv[position + 1]}")

    def flush() -> None:
        nonlocal commits
        if sha and subject:
            items.append(" ".join(x for x in (sha, author, subject) if x))
            commits += 1

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Author:"):
            author = stripped[7:].split("<", 1)[0].strip()
            continue
        match = re.match(r"^commit ([0-9a-f]{7,40})", stripped)
        if match:
            flush()
            sha, subject, author = match.group(1), "", ""
            continue
        oneline = re.match(r"^([0-9a-f]{7,40})\s+(\S.*)$", stripped)
        if oneline:
            flush()
            sha, subject, author = oneline.group(1), oneline.group(2), ""
            continue
        if stripped.startswith(("diff --git", "index ", "--- ", "+++ ", "@@ ")):
            continue
        if stripped.startswith(("+", "-")) and sha:
            diff_lines.append(stripped)
            continue
        if not subject and stripped and not stripped.startswith(
                ("Date:", "Merge:", "Author:")):
            subject = stripped
    flush()
    if not items:
        # Не история коммитов (blame и т.п.): отдаём строки окна.
        items = _head_tail([ln.strip() for ln in text.splitlines() if ln.strip()])
    else:
        items = _head_tail(items)
    if diff_lines:
        items += _head_tail(diff_lines, head=40, tail=10)
    counts: dict[str, int] = {"commits": commits}
    if not commits and items:
        counts = {"lines": len(items)}
    if "diff --git" in text:
        counts["files"] = len(re.findall(r"^diff --git ", text, re.M))
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts, items)
    return True


def _ref_list(doc: OutputDoc) -> bool:
    text = _raw(doc)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines and doc.exit_code != 0:
        lines = _error_lines(text)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"refs": len(lines)}, _head_tail(lines))
    return True


def _push_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    counts = {"updated": 0, "rejected": 0, "new": 0}
    items = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or _NOISE_RX.match(stripped):
            continue
        if "[rejected]" in stripped:
            counts["rejected"] += 1
            items.append(stripped)
        elif "[new" in stripped:
            counts["new"] += 1
            items.append(stripped)
        elif re.search(r"\.{2,}\s+\S+\s+->\s+\S+", stripped) or re.match(
                r"^\S+\s+->\s+\S+", stripped) or re.match(
                r"^[0-9a-f]+\.\.[0-9a-f]+", stripped):
            counts["updated"] += 1
            items.append(stripped)
    if not items and doc.exit_code != 0:
        items = _error_lines(text)
    _finish(doc, "ok" if doc.exit_code == 0 and not counts["rejected"] else "failed",
            counts, _head_tail(items))
    return True


def _commit_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    counts = {"files": 0, "insertions": 0, "deletions": 0}
    match = re.search(r"(\d+) files? changed(?:, (\d+) insertions?\(\+\))?"
                      r"(?:, (\d+) deletions?\(-\))?", text)
    if match:
        counts = {"files": int(match.group(1) or 0),
                  "insertions": int(match.group(2) or 0),
                  "deletions": int(match.group(3) or 0)}
    items = [ln.strip() for ln in text.splitlines()
             if re.match(r"^(\[\S+ \S+\]|\d+ files? changed|[MADRC]\s+|"
                         r"create mode|delete mode|rename )", ln.strip())][:200]
    if not items and doc.exit_code != 0:
        items = _error_lines(text)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts,
            _head_tail(items))
    return True


# --- search/docker/gh (W5) ----------------------------------------------

def _locations(doc: OutputDoc) -> bool:
    text = _raw(doc)
    per_file: dict[str, int] = {}
    hits = 0
    for line in text.splitlines():
        match = _PATH_LINE_RX.match(line)
        if match:
            per_file[match.group(1)] = per_file.get(match.group(1), 0) + 1
            hits += 1
    items = [f"{name} ({count})" for name, count in per_file.items()]
    if not items:
        # Формат без номеров строк (find/ls/tree): путь — сама строка.
        items = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if text.strip() and not any(("/" in it or "." in it) for it in items):
            return False          # неоднозначный формат — отказ (6.24)
        per_file = {}
        hits = len(items)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"files": len(per_file), "hits": hits}, _head_tail(items))
    return True


def _inventory(doc: OutputDoc) -> bool:
    text = _raw(doc)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    items = [ln for ln in lines if not ln.startswith(("#", "$"))]
    if not items and doc.exit_code != 0:
        items = _error_lines(text)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"objects": len(items)}, _head_tail(items))
    return True


def _http_result(doc: OutputDoc) -> bool:
    """HTTP-ответ: код + размер + превью тела.

    Тело — часто и есть цель команды (``curl -s``): без превью агенту
    пришлось бы читать ``stdout`` или повторять запрос (6.20).
    """
    text = _raw(doc)
    code = 0
    body = text
    for line in reversed(text.splitlines()):
        if re.fullmatch(r"[1-5]\d\d", line.strip()):
            code = int(line.strip())
            body = text[:text.rfind(line)].rstrip("\n")
            break
    items = _head_tail([ln for ln in body.splitlines() if ln.strip()],
                       head=20, tail=10)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"http_code": code,
             "bytes": len(text.encode("utf-8", errors="replace"))},
            items or None)
    return True


def _script_result(doc: OutputDoc) -> bool:
    """Generic script result: verdict, line/error counts, error lines only.

    A successful non-empty stdout is the result itself: keep the digest
    (6.20) instead of replacing it with ``ok lines=N``.
    """
    text = _raw(doc)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    errors = _error_lines(text)
    if not errors and doc.exit_code == 0 and lines:
        doc.provenance["content_delivery"] = True
        return False
    verdict = ("failed" if doc.exit_code != 0 or errors
               else ("empty" if not lines else "ok"))
    _finish(doc, verdict, {"lines": len(lines), "errors": len(errors)},
            errors[:20] or None)
    return True


_BUILDERS = {
    "verdict_failures": _failures,
    "script_result": _script_result,
    "change_set": _change_set,
    "history": _history,
    "ref_list": _ref_list,
    "push_result": _push_result,
    "commit_result": _commit_result,
    "locations": _locations,
    "inventory": _inventory,
    "http_result": _http_result,
}


def build(slug: str, doc: OutputDoc, name: str = "") -> bool:
    """Построить ответ по slug; отказ → ``False`` (verdict остаётся None)."""
    builder = _BUILDERS.get(slug)
    if builder is None:
        return False
    if slug == "verdict_failures":
        return bool(builder(doc, name.rsplit("/", 1)[-1] if name else ""))
    if slug == "change_set":
        return bool(builder(doc, name))
    return bool(builder(doc))

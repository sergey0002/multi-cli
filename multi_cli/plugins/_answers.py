"""_answers.py — канонические ответы плагинов (конституция 6.17–6.26).

Плагин объявляет ``answers`` (slug из 6.18), а движок вызывает :func:`build`
после ``transform``. Ответ строится по ``raw_text``/``stderr_text`` (не по
digest), поэтому усечение digest не влияет на счётчики.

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
})

_ERROR_LINE_RX = re.compile(r"(?i)\b(error|fatal|panic|exception|traceback)\b")
_PATH_LINE_RX = re.compile(r"^(.+?):(\d+):")
_SHA_LINE_RX = re.compile(r"^[0-9a-f]{7,40}\s+\S")
_COMMIT_LINE_RX = re.compile(r"^commit [0-9a-f]{7,40}", re.M)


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
    return items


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
            items: list[str] | None) -> None:
    truncated = bool(items) and any(" lines omitted " in it for it in items)
    doc.answer(verdict, counts, items,
               _where(doc, errors=verdict == "failed", truncated=truncated))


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
        items = _items(text, (r"^FAILED ", r"^ERROR ", r"^_{3,} .+ _{3,}$",
                              r"^\s*assert\b", r"^E\s", r"^\S+\.py:\d+:",
                              r"^=+ .*(failed|passed|error).* =+$"))
    elif kind in ("jest", "jest-npx"):
        passed = _count(r"(\d+) passed", text)
        failed = _count(r"(\d+) failed", text)
        skipped = _count(r"(\d+) skipped", text) + _count(r"(\d+) todo", text)
        errors = _count(r"(\d+) error", text)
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
        match = re.search(r"test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", text)
        if match:
            passed, failed, skipped = (int(match.group(i)) for i in (1, 2, 3))
        failed = failed or len(re.findall(r"^test .* \.\.\. FAILED", text, re.M))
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
            # Группировка по файлу: eslint печатает путь отдельной строкой,
            # затем ``line:col error ...`` — суммируем на файл.
            per_file: dict[str, int] = {}
            current = ""
            for line in text.splitlines():
                stripped = line.strip()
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
            errors = _count(r"Found (\d+) error", text)
            items = _items(text, (r"^.+?\(\d+,\d+\): error", r"^.+?:\d+: error"))
        elif kind == "prettier":
            errors = 0
            skipped = len(re.findall(r"^\[warn\]", text, re.M))
            items = _items(text, (r"^\[warn\]",))
        else:  # clippy
            errors = len(re.findall(r"^error(?:\[|:)", text, re.M))
            skipped = len(re.findall(r"^warning:", text, re.M))
            items = _items(text, (r"^error", r"^warning:", r"-->",
                                  r"expected ", r"^\s*\d+ \|"))
        failed = errors
    else:  # cargo / npm / pip / docker build, npm run
        errors = len(re.findall(
            r"(?im)^(npm err!|npm error|err!|error:|error\[|fatal:|panic:|"
            r"traceback|exception|the command '.*' failed|build failed|"
            r"command not found|cannot find module)", text))
        skipped = len(re.findall(r"(?im)^warning[: ]", text))
        items = _items(text, (r"^npm err!", r"^npm error", r"^err!", r"^error",
                              r"^error\[", r"^fatal", r"^panic", r"^traceback",
                              r"command not found", r"cannot find module",
                              r"^\s*--> ", r"^\s*\d+ \|", r"expected `",
                              r"^#\d+ (DONE|ERROR)",
                              r"^Successfully (built|installed)",
                              r"^added \d+ packages", r"^Build complete",
                              r"^Done in", r"^\+ \S+@"))
        failed = errors
    if not errors and not failed and doc.exit_code != 0:
        # Ошибки без итоговой строки: считаем по строкам.
        error_lines = [ln for ln in text.splitlines() if _ERROR_LINE_RX.search(ln)]
        errors = failed = len(error_lines)
        items = items or error_lines[:200]
    _finish(doc, _verdict(doc, failed, errors),
            {"passed": passed, "failed": failed, "skipped": skipped, "errors": errors},
            items)
    return True


# --- git (W3/W4) ---------------------------------------------------------

def _change_set(doc: OutputDoc, kind: str) -> bool:
    text = _raw(doc)
    if kind.endswith("/stash") or kind == "stash":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        doc.answer("ok" if doc.exit_code == 0 else "failed",
                   {"stashes": len(lines)}, _head_tail(lines),
                   _where(doc, errors=doc.exit_code != 0))
        return True
    counts = {"added": 0, "modified": 0, "deleted": 0, "untracked": 0}
    items: list[str] = []
    if kind.endswith("/status") or kind == "status":
        for line in text.splitlines():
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
    else:  # git diff / git add -A --stat
        current = None
        for line in text.splitlines():
            if line.startswith("diff --git "):
                current = line.split(" b/", 1)[-1]
                counts["modified"] += 1
                if current:
                    items.append(f"modified {current}")
            elif line.startswith("new file mode") and current:
                counts["added"] += 1
                items.append(f"added {current}")
            elif line.startswith("deleted file mode") and current:
                counts["deleted"] += 1
                items.append(f"deleted {current}")
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts, items[:200])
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
        # Не похоже на историю коммитов: отдаём строки окна, чтобы ответ
        # не терял содержание digest'а (движок оставит более полный текст).
        items = _head_tail([ln.strip() for ln in text.splitlines() if ln.strip()])
    else:
        items = _head_tail(items)
    if diff_lines:
        items += _head_tail(diff_lines, head=40, tail=10)
    counts: dict[str, int] = {"commits": commits}
    if "diff --git" in text:
        counts["files"] = len(re.findall(r"^diff --git ", text, re.M))
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts, items)
    return True


def _ref_list(doc: OutputDoc) -> bool:
    text = _raw(doc)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"refs": len(lines)}, _head_tail(lines))
    return True


def _push_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    counts = {"updated": 0, "rejected": 0, "new": 0}
    items = []
    for line in text.splitlines():
        if "[rejected]" in line:
            counts["rejected"] += 1
            items.append(line.strip())
        elif "[new" in line:
            counts["new"] += 1
            items.append(line.strip())
        elif re.search(r"\.{2,}\s+\S+\s+->\s+\S+", line) or re.match(
                r"^\s*[0-9a-f]+\.\.[0-9a-f]+", line):
            counts["updated"] += 1
            items.append(line.strip())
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
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"objects": len(items)}, _head_tail(items))
    return True


def _http_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    code = 0
    for line in reversed(text.splitlines()):
        if re.fullmatch(r"[1-5]\d\d", line.strip()):
            code = int(line.strip())
            break
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"http_code": code,
             "bytes": len(text.encode("utf-8", errors="replace"))}, None)
    return True


_BUILDERS = {
    "verdict_failures": _failures,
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

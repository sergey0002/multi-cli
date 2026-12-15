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

import json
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


def _count_last(pattern: str, text: str, default: int = 0) -> int:
    # Последнее совпадение: итоговая строка pytest/jest стоит в конце вывода.
    matches = re.findall(pattern, text, re.MULTILINE)
    if not matches:
        return default
    try:
        return int(matches[-1])
    except (IndexError, ValueError):
        return default


def _sorted_counts(per_file: dict[str, int]) -> list[str]:
    # Группы по убыванию счётчика, при равенстве — по пути (§6.20).
    return [f"{name} ({count})" for name, count in
            sorted(per_file.items(), key=lambda kv: (-kv[1], kv[0]))]


def _dedup(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _error_lines(text: str, limit: int = 100000) -> list[str]:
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


def _items(text: str, patterns: tuple[str, ...], limit: int = 100000) -> list[str]:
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
    limit = int(doc.settings.get("answer_where_max_bytes", 800) or 0)
    large = len((doc.raw_text or "")) > limit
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
    return items[:head] + [f"… [{omitted} lines omitted]"] + items[-tail:]


def _finish(doc: OutputDoc, verdict: str, counts: dict[str, int],
            items: list[str] | None,
            where: dict[str, str] | None = None) -> None:
    cap = int(doc.settings.get("answer_max_items", 20) or 20)
    truncated = bool(items) and (len(items) > cap
                                 or any("lines omitted" in it for it in items))
    if where is None:
        where = _where(doc, errors=verdict == "failed", truncated=truncated)
    doc.answer(verdict, counts, _dedup(items or []) or None, where)


def _verdict(doc: OutputDoc, failed: int, errors: int) -> str:
    if doc.status in ("error", "timeout") or doc.exit_code != 0 or failed or errors:
        return "failed"
    return "ok"


# --- verdict_failures (W1/W2) -------------------------------------------

_PYTEST_SUMMARY_TOKEN = re.compile(
    r"\b\d+\s+(?:passed|failed|skipped|xfailed|xpassed|deselected|errors?|warnings?)\b"
    r"|\bno tests ran\b")
_PYTEST_SUMMARY_END = re.compile(
    r"\bin\s+\d+(?:\.\d+)?s(?:\s*\([^)]*\))?\s*$")


def _pytest_summary_lines(text: str) -> list[str]:
    """Финальные summary-строки pytest (без служебных заголовков секций)."""
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        decorated = re.fullmatch(r"=+\s*(.*?)\s*=+", line)
        if decorated:
            body = decorated.group(1).strip()
        elif _PYTEST_SUMMARY_END.search(line):
            body = line
        else:
            continue
        if not _PYTEST_SUMMARY_TOKEN.search(body):
            continue
        out.append(body)
    return out


def _pytest_items(text: str) -> list[str]:
    """Один item на упавший тест: имя + первая причина (без служебных заголовков)."""
    blocks = re.split(r"(?m)^_{3,} (?![Cc]overage(?:\s*:|\b))(.*?) _{3,}$", text)
    if len(blocks) > 2:
        items = []
        for i in range(1, len(blocks) - 1, 2):
            name = blocks[i].strip()
            reason = ""
            fallback = ""
            for line in blocks[i + 1].splitlines():
                s = line.strip()
                if s.startswith("E ") or s.startswith("E\t"):
                    reason = s[1:].strip()
                    break
                if not fallback and (s.startswith("assert") or s.startswith("> assert")):
                    fallback = s.lstrip("> ").strip()
            items.append(f"{name}: {reason or fallback}" if (reason or fallback) else name)
        return _dedup(items)
    items = []
    for line in text.splitlines():
        m = re.match(r"^FAILED (\S+)(?: - (.*))?$", line.strip())
        if m:
            items.append(f"{m.group(1)}: {m.group(2).strip()}" if m.group(2) else m.group(1))
    if items:
        return _dedup(items)
    return _items(text, (r"^FAILED ", r"^ERROR ", r"^\s*assert\b", r"^E\s",
                         r"^\S+\.py:\d+:"))


def _jest_items(text: str) -> list[str]:
    """Один item на упавший сьют: FAIL-строка + детали Expected/Received/●."""
    items: list[str] = []
    current: str | None = None
    for line in text.splitlines():
        s = line.strip()
        if re.match(r"^FAIL\s", s):
            if current:
                items.append(current)
            current = s
        elif current and s.startswith(("Expected:", "Received:", "●")):
            current = f"{current} {s}"
    if current:
        items.append(current)
    if items:
        return _dedup(items)
    return _items(text, (r"^\s*FAIL\s", r"^\s*●\s", r"^\s*Expected:",
                         r"^\s*Received:", r"^Tests:", r"^Test Suites:"))


def _go_items(text: str) -> list[str]:
    """Один item на упавший тест: --- FAIL: Name + детали."""
    items: list[str] = []
    current: str | None = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^--- FAIL: (\S+)", s)
        if m:
            if current:
                items.append(current)
            current = m.group(1)
        elif current and s and not s.startswith(("FAIL", "ok ", "?")):
            current = f"{current}: {s}"
    if current:
        items.append(current)
    if items:
        return _dedup(items)
    return _items(text, (r"^--- FAIL", r"^\s*--- FAIL", r"_test\.go:\d+:",
                         r"^FAIL\b", r"^# "))


def _unquote_git_path(s: str) -> str:
    """core.quotePath: "caf\\303\\251.py" → café.py (октальные байты как UTF-8)."""
    if len(s) < 2 or not (s.startswith('"') and s.endswith('"')):
        return s
    inner = s[1:-1]
    out = bytearray()
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch == "\\" and i + 1 < len(inner):
            nxt = inner[i + 1]
            oct_digits = inner[i + 1:i + 4]
            if len(oct_digits) == 3 and all(c in "01234567" for c in oct_digits):
                out.append(int(oct_digits, 8))
                i += 4
                continue
            out.extend({"n": b"\n", "t": b"\t", '"': b'"', "\\": b"\\"}.get(
                nxt, nxt.encode("utf-8", errors="replace")))
            i += 2
            continue
        out.extend(ch.encode("utf-8", errors="replace"))
        i += 1
    return out.decode("utf-8", errors="replace")


def _display_path(s: str) -> str:
    """Путь git-статуса: распарсить rename ``old -> new`` с возможным квотингом."""
    s = s.strip()
    if s.startswith('"'):
        end = 1
        while end < len(s):
            if s[end] == "\\":
                end += 2
                continue
            if s[end] == '"':
                break
            end += 1
        first, rest = s[:end + 1], s[end + 1:].strip()
        if rest.startswith("->"):
            return f"{_unquote_git_path(first)} -> {_unquote_git_path(rest[2:].strip())}"
    return _unquote_git_path(s)


def _rust_diag_counts(text: str) -> tuple[int, int]:
    """Заголовки Rust-диагностик без summary-строк компиляции."""
    errors = warnings = 0
    for ln in text.splitlines():
        s = ln.strip()
        if re.match(r"^error(\[|:)", s) and "could not compile" not in s:
            errors += 1
        elif re.match(r"^warning: ", s) and "generated" not in s:
            warnings += 1
    return errors, warnings


def _rust_items(text: str) -> list[str]:
    """Один item на диагностику: заголовок + локация + первая строка expected."""
    items: list[str] = []
    current: str | None = None
    reason_done = False
    snippet_done = False
    for ln in text.splitlines():
        s = ln.strip()
        if (re.match(r"^(error(\[|:)|warning: )", s)
                and "could not compile" not in s
                and not ("generated" in s and s.startswith("warning"))):
            if current:
                items.append(current)
            current = s
            reason_done = False
            snippet_done = False
        elif current and s.startswith("-->"):
            current = f"{current} ({s[3:].strip()})"
        elif current and not reason_done and "expected " in s:
            _snip = s.split(" | ", 1)[-1] if " | " in s else s
            current = f"{current} {_snip.strip()}"
            reason_done = True
        elif current and not snippet_done and (s.startswith("|") or (s.split("|", 1)[0].strip().isdigit() and "|" in s)):
            _snip2 = s.split("|", 1)[-1].strip()
            if _snip2:
                current = f"{current} {_snip2}"
                snippet_done = True
    if current:
        items.append(current)
    return _dedup(items)


def _node_items(text: str) -> list[str]:
    """Один item на упавший тест: not ok имя + первая error-строка деталей."""
    items: list[str] = []
    current: str | None = None
    done = False
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^not ok \d+ - (.+)$", s)
        if m:
            if current:
                items.append(current)
            current = m.group(1)
            done = False
        elif current and not done and s.startswith("error:"):
            current = f"{current}: {s}"
            done = True
    if current:
        items.append(current)
    if items:
        return _dedup(items)
    spec = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("✖")]
    if spec:
        return _dedup(spec)
    return _items(text, (r"^not ok ", r"^\s+error:", r"^\s+stack:"))


def _unittest_items(text: str) -> list[str]:
    """Один item на падение: заголовок FAIL/ERROR + финальное исключение блока."""
    blocks = re.split(r"(?m)^(FAIL|ERROR): (.+)$", text)
    if len(blocks) <= 2:
        return _items(text, (r"^FAIL:", r"^ERROR:", r"^\s*AssertionError"))
    items = []
    for i in range(1, len(blocks) - 1, 3):
        kind, name, body = blocks[i], blocks[i + 1].strip(), blocks[i + 2]
        reason = ""
        fallback = ""
        for line in body.splitlines():
            s = line.strip()
            if re.match(r"^[\w.]+(?:Error|Exception|Failure|Warning):", s) or s.startswith("AssertionError"):
                reason = s
            elif not fallback and s.startswith("assert"):
                fallback = s
        items.append(f"{kind}: {name}: {reason or fallback}" if (reason or fallback)
                     else f"{kind}: {name}")
    return _dedup(items)


def _cargo_items(text: str) -> list[str]:
    """Один item на упавший тест: имя из секции failures + причина из его блока."""
    idx = text.rfind("\nfailures:\n")
    names: list[str] = []
    if idx >= 0:
        for ln in text[idx + len("\nfailures:\n"):].splitlines():
            s = ln.strip()
            if not s:
                if names:
                    break
                continue
            if ln[:1].isspace() and "::" in s and " " not in s:
                names.append(s)
            elif names:
                break
    if not names:
        return _items(text, (r"^failures:", r"^---- ", r"^test .* \.\.\. FAILED",
                             r"panicked", r"^error"))
    items = []
    for name in names:
        reason = ""
        m = re.search(rf"^---- {re.escape(name)} stdout ----$", text, re.M)
        if m:
            block = text[m.end():]
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            for j, ln in enumerate(lines):
                if "panicked at" in ln:
                    reason = lines[j + 1] if j + 1 < len(lines) else re.sub(
                        r"^thread '[^']*' panicked at \S+:\d+:\d+:\s*", "", ln)
                    break
                if "assertion" in ln:
                    reason = ln
                    break
        items.append(f"{name}: {reason}" if reason else name)
    return _dedup(items)


def _failures(doc: OutputDoc, kind: str) -> bool:
    text = _raw(doc)
    passed = failed = skipped = errors = warnings = 0
    items: list[str] = []
    if kind in ("pytest", "pytest-module"):
        reports = _pytest_summary_lines(text)
        header_rx = r"^_{3,} (?![Cc]overage(?:\s*:|\b)).+ _{3,}$"
        if len(reports) > 1:
            # Несколько terminal-отчётов (склейка/перезапуски): не суммируем
            # и не берём последний молча — явный отказ отвечать (6.24).
            return False
        if reports:
            summary = reports[0]
            passed = _count(r"(\d+) passed", summary)
            failed = _count(r"(\d+) failed", summary)
            skipped = sum(_count(p, summary) for p in (
                r"(\d+) skipped", r"(\d+) xfailed", r"(\d+) xpassed",
                r"(\d+) deselected"))
            errors = _count(r"(\d+) errors?", summary)
        else:
            # Финального summary нет (например, pipeline его срезал): падения
            # видны по заголовкам FAILURES/тестов; успех без отчёта не
            # подтверждается (иначе hint_ok соврал бы «tests: passed»).
            failed = len(re.findall(header_rx, text, re.M))
            errors = len(re.findall(r"^ERROR ", text, re.M))
            if not (failed or errors or doc.exit_code != 0
                    or doc.status in ("error", "timeout")):
                return False
        cov_gate_failed = "Required test coverage" in text and "not reached" in text
        if cov_gate_failed and not failed and not errors:
            errors = 1
        items = _pytest_items(text)
        if cov_gate_failed:
            items = [*items, "coverage: FAIL Required test coverage not reached"]
    elif kind in ("jest", "jest-npx"):
        passed = _count_last(r"(\d+) passed", text)
        failed = _count_last(r"(\d+) failed", text)
        skipped = _count_last(r"(\d+) skipped", text) + _count_last(r"(\d+) todo", text)
        errors = _count_last(r"(\d+) error", text)
        # Без итоговой строки counts берутся из FAIL/PASS-строк.
        failed = failed or len(re.findall(r"^\s*FAIL\s", text, re.M))
        passed = passed or len(re.findall(r"^\s*PASS\s", text, re.M))
        items = _jest_items(text)
    elif kind == "go-test":
        passed = len(re.findall(r"^--- PASS:", text, re.M))
        failed = len(re.findall(r"^--- FAIL:", text, re.M))
        if not passed and not failed:
            # Не-verbose вывод: тесты поименно не видны, счёт — по пакетам ok.
            passed = len(re.findall(r"^ok\s", text, re.M))
        skipped = len(re.findall(r"^--- SKIP:", text, re.M))
        errors = _count(r"(\d+) build failed", text)
        items = _go_items(text)
    elif kind == "cargo-test":
        results = re.findall(r"test result: \w+\. (\d+) passed; (\d+) failed"
                             r"(?:; (\d+) ignored)?", text)
        if results:
            passed = sum(int(m[0]) for m in results)
            failed = sum(int(m[1]) for m in results)
            skipped = sum(int(m[2] or 0) for m in results)
        failed = failed or len(re.findall(r"^test .* \.\.\. FAILED", text, re.M))
        failed = failed or len(re.findall(r"^failures:$", text, re.M))
        errors = len(re.findall(r"^error(?:\[|:)", text, re.M))
        items = _cargo_items(text)
    elif kind in ("ruff", "eslint", "tsc", "mypy", "prettier", "clippy"):
        if kind == "ruff":
            # Один item на находку: concise ``file:line:col CODE msg`` целиком
            # или full-формат (заголовок + строка `` --> file:line:col``).
            finding_items: list[str] = []
            raw_lines = text.splitlines()
            ri = 0
            while ri < len(raw_lines):
                s = raw_lines[ri].strip()
                m_full = re.match(r"^(error|warning)(?:\[([^\]]+)\])?: (.*)$", s)
                if m_full and ri + 1 < len(raw_lines):
                    loc = re.match(r"^\s*-->\s*(.+?):(\d+):(\d+)\s*$", raw_lines[ri + 1])
                    if loc:
                        code = m_full.group(2) or ""
                        finding_items.append(
                            f"{loc.group(1)}:{loc.group(2)}:{loc.group(3)} {code} "
                            f"{m_full.group(3)}".replace("  ", " ").strip())
                        ri += 2
                        continue
                if re.match(r"^.+?:\d+:\d+: [A-Z]+\d+ ", s):
                    finding_items.append(s)
                ri += 1
            items = _head_tail(finding_items, head=14, tail=5)
            errors = _count(r"Found (\d+) error", text) or len(finding_items)
            warnings = _count(r"Found (\d+) warning", text)
        elif kind == "eslint":
            # Форматы: stylish (путь отдельной строкой), unix (severity в конце
            # в скобках), compact (``line X, col Y, Error - msg``).
            findings: list[tuple[str, str]] = []
            current = ""
            for line in text.splitlines():
                s = line.strip()
                m_unix = re.match(r"^(.+?):(\d+):(\d+): (.*?)\s*\[(Error|Warning)/", s)
                m_compact = re.match(r"^(.+?): line (\d+), col (\d+), (Error|Warning) - (.*)$", s)
                m_stylish = re.match(r"^(\d+):(\d+)\s+(error|warning)\s+(.*)$", s)
                if m_unix:
                    sev = m_unix.group(5).lower()
                    findings.append((sev, f"{m_unix.group(1)}:{m_unix.group(2)}:"
                                           f"{m_unix.group(3)} {sev} {m_unix.group(4).strip()}"))
                elif m_compact:
                    sev = m_compact.group(4).lower()
                    findings.append((sev, f"{m_compact.group(1)}:{m_compact.group(2)}:"
                                           f"{m_compact.group(3)} {sev} {m_compact.group(5).strip()}"))
                elif m_stylish and current:
                    sev = m_stylish.group(3)
                    findings.append((sev, f"{current}:{m_stylish.group(1)}:"
                                           f"{m_stylish.group(2)} {sev} {m_stylish.group(4).strip()}"))
                elif (s and not line[:1].isspace() and not s.startswith("✖")
                        and ("problems" not in s)
                        and ("/" in s or s.endswith((".js", ".ts", ".tsx", ".jsx")))):
                    current = s
            summary_m = re.findall(
                r"(\d+) problems?\s*\((\d+) errors?,\s*(\d+) warnings?\)", text)
            if summary_m:
                _t, errors, warnings = summary_m[-1]
                errors, warnings = int(errors), int(warnings)
            else:
                errors = sum(1 for sev, _it in findings if sev == "error")
                warnings = sum(1 for sev, _it in findings if sev == "warning")
            items = _head_tail([it for _sev, it in findings], head=14, tail=5)
        elif kind in ("tsc", "mypy"):
            err_lines = [ln.strip() for ln in text.splitlines()
                         if re.match(r"^.+?\(\d+,\d+\): error|^.+?:\d+:\d+ - error"
                                     r"|^.+?:\d+: error|^error (?:TS\d+|:)", ln.strip())]
            errors = _count(r"Found (\d+) error", text) or len(err_lines)
            items = _head_tail(err_lines, head=14, tail=5)
        elif kind == "prettier":
            warn_lines = [ln.strip() for ln in text.splitlines()
                          if re.match(r"^\[warn\] ", ln.strip())
                          and "Code style issues" not in ln]
            err_lines = [ln.strip() for ln in text.splitlines()
                         if ln.strip().startswith("[error]")]
            warnings = len(warn_lines)
            errors = len(err_lines)
            items = _head_tail(err_lines + warn_lines, head=14, tail=5)
        else:  # clippy
            errors, warnings = _rust_diag_counts(text)
            items = _head_tail(_rust_items(text), head=14, tail=5)
        failed = errors or (1 if kind == "prettier" and warnings else 0)
    elif kind == "unittest":
        ran = _count(r"Ran (\d+) tests?", text)
        expected = _count(r"expected failures=(\d+)", text)
        unexpected = _count(r"unexpected successes?=(\d+)", text)
        clean = re.sub(r"expected failures=\d+", "", text)
        failed = _count(r"failures=(\d+)", clean) + unexpected
        errors = _count(r"errors=(\d+)", text)
        skipped = _count(r"skipped=(\d+)", text)
        passed = max(ran - failed - errors - skipped - expected, 0) if ran else 0
        items = _unittest_items(text)
    elif kind == "node-test":
        def _sum(pat: str) -> int | None:
            m = re.search(pat, text, re.M)
            return int(m.group(1)) if m else None

        ok_lines = [ln for ln in text.splitlines()
                    if re.match(r"^ok \d+", ln) and "# SKIP" not in ln and "# TODO" not in ln]
        todo_lines = [ln for ln in text.splitlines()
                      if re.match(r"^(ok|not ok) \d+", ln) and "# TODO" in ln]
        passed = _sum(r"# pass (\d+)")
        if passed is None:
            passed = _sum(r"^(?:ℹ\s*)?pass (\d+)")
        if passed is None:
            passed = len(ok_lines) or len(re.findall(r"^✔ ", text, re.M))
        failed = _sum(r"# fail (\d+)")
        if failed is None:
            failed = _sum(r"^(?:ℹ\s*)?fail (\d+)")
        if failed is None:
            failed = len([ln for ln in text.splitlines()
                          if re.match(r"^not ok ", ln) and "# TODO" not in ln]) \
                or len(re.findall(r"^✖ ", text, re.M))
        has_skipped_summary = _sum(r"# skipped (\d+)") is not None
        skipped = _sum(r"# skipped (\d+)")
        if skipped is None:
            skipped = _sum(r"^(?:ℹ\s*)?skipped (\d+)")
        if skipped is None:
            skipped = len([ln for ln in text.splitlines()
                           if re.match(r"^(ok|not ok) \d+", ln)
                           and ("# SKIP" in ln or "# TODO" in ln)])
        if has_skipped_summary:
            skipped += _count(r"# todo (\d+)", text)
        errors = (_sum(r"# errored (\d+)") or 0) + (_sum(r"# cancelled (\d+)") or 0)
        items = _node_items(text)
    elif kind == "npm-run":
        glines = text.splitlines()
        ts_lines = [ln.strip() for ln in glines
                    if re.match(r"^.+?\(\d+,\d+\): error|^.+?:\d+: error|^ERROR\b",
                                ln.strip())]
        npm_code = [ln.strip() for ln in glines
                    if ln.strip().startswith("npm error code")]
        errors = len(ts_lines) or (1 if npm_code else 0)
        warnings = len([ln for ln in glines if ln.strip().startswith("npm warn ")])
        items = _head_tail(ts_lines, head=14, tail=5) or _items(
            text, (r"^npm error code", r"^ERROR\b"))
        failed = errors
    elif kind in ("npm-i", "npm-install"):
        glines = text.splitlines()
        npm_err = [ln.strip() for ln in glines if ln.strip().startswith("npm error ")]
        meaningful = [ln for ln in npm_err if "complete log of this run" not in ln]
        errors = 1 if meaningful else 0
        warnings = len([ln for ln in glines if ln.strip().startswith("npm warn ")])
        succ = _items(text, (r"^added \d+ packages", r"^Successfully installed",
                             r"^#\d+ DONE"))
        items = _head_tail(meaningful + succ, head=9, tail=5) or succ
        failed = errors
    elif kind in ("pip-install", "pip3-install"):
        glines = text.splitlines()
        if re.search(r"subprocess-exited-with-error|did not run successfully|"
                     r"Failed building wheel", text, re.I):
            errors = 1
        else:
            errors = len([ln for ln in glines
                          if re.match(r"(?i)^(error:|error\[|fatal:)", ln.strip())])
        warnings = len([ln for ln in glines if ln.strip().startswith("npm warn ")])
        items = _items(text, (r"^× ", r"^ERROR:", r"^error", r"^error\[",
                              r"subprocess-exited-with-error", r"did not run successfully"))
        failed = errors
    else:  # cargo / cargo-build / docker-build
        glines = text.splitlines()
        rust_e, rust_w = _rust_diag_counts(text)
        extra_err = [ln.strip() for ln in glines
                     if re.match(r"(?i)^(err!|fatal:|panic:|traceback|exception|"
                                 r"the command '.*' failed|build failed|"
                                 r"command not found|cannot find module|"
                                 r"#\d+ ERROR\b|returned a non-zero code)",
                                 ln.strip())
                     and "could not compile" not in ln]
        errors = rust_e + len(extra_err)
        warnings = rust_w
        items = _dedup(_rust_items(text) + _items(
            text, (r"^#\d+ (DONE|ERROR)", r"returned a non-zero code",
                   r"^Successfully (built|installed|tagged)",
                   r"^#\d+ naming to .* done", r"^Build complete",
                   r"^Done in", r"^\+ \S+@", r"^fatal", r"^panic", r"^traceback",
                   r"command not found", r"cannot find module")))
        items = [it for it in items if "could not compile" not in it]
        items = _head_tail(items, head=14, tail=5)
        failed = errors
    if not errors and not failed and doc.exit_code != 0:
        errors = len(_error_lines(text))
    if not items and _verdict(doc, failed, errors) == "failed":
        items = _error_lines(text)          # причина провала — в ответе (6.20)
    counts = {"passed": passed, "failed": failed, "skipped": skipped, "errors": errors}
    if warnings:
        counts["warnings"] = warnings
    _finish(doc, _verdict(doc, failed, errors), counts, items)
    return True


# --- git (W3/W4) ---------------------------------------------------------

def _change_set(doc: OutputDoc, kind: str) -> bool:
    text = _raw(doc)
    argv = list(doc.argv or ())
    if kind.endswith("/stash") or kind == "stash":
        sub = None
        skip_next = False
        for tok in argv[2:]:
            if skip_next:
                skip_next = False
                continue
            if tok in ("-m", "--message"):
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            sub = tok
            break
        if sub != "list":
            return False  # pop/apply/show/bare — не инвентарь (явный отказ)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                {"stashes": len(lines)}, _head_tail(lines))
        return True
    if "--check" in argv:
        # git diff --check: whitespace-ошибки, exit 1 при наличии (T24).
        issues = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "failed" if doc.exit_code != 0 else "ok",
                {"issues": len(issues)}, _head_tail(issues) or None)
        return True
    if "--stat" in argv or "--numstat" in argv or "--shortstat" in argv:
        # git diff --stat/--shortstat: summary-строка; --numstat: строки по файлам (T24).
        items = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if "--numstat" in argv:
            files_n = ins_n = del_n = 0
            for ln in items:
                parts = ln.split("\t")
                if len(parts) >= 3:
                    files_n += 1
                    if parts[0].isdigit():
                        ins_n += int(parts[0])
                    if parts[1].isdigit():
                        del_n += int(parts[1])
            stat_counts = {"files": files_n, "insertions": ins_n, "deletions": del_n}
        else:
            stat_counts = {"files": _count(r"(\d+) files? changed", text),
                           "insertions": _count(r"(\d+) insertions?\(\+\)", text),
                           "deletions": _count(r"(\d+) deletions?\(-\)", text)}
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                stat_counts, _head_tail(items) or None)
        return True
    if "--name-only" in argv:
        names = [ln.strip() for ln in text.splitlines() if ln.strip()]
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                {"files": len(names)}, _head_tail(names) or None)
        return True
    if "--name-status" in argv:
        ns_counts: dict[str, int] = {"added": 0, "modified": 0, "deleted": 0, "untracked": 0}
        ns_items: list[str] = []
        for ln in text.splitlines():
            if not ln.strip():
                continue
            parts = ln.split("\t")
            letter = parts[0].strip()[:1]
            if letter == "R" and len(parts) >= 3:
                ns_counts["modified"] += 1
                ns_items.append(f"renamed {_unquote_git_path(parts[1])} -> {_unquote_git_path(parts[2])}")
            elif letter == "C" and len(parts) >= 3:
                ns_counts["added"] += 1
                ns_items.append(f"copied {_unquote_git_path(parts[1])} -> {_unquote_git_path(parts[2])}")
            elif letter in "AMDTU" and len(parts) >= 2:
                label = {"A": "added", "M": "modified", "D": "deleted",
                         "T": "retyped", "U": "unmerged"}[letter]
                if letter == "U":
                    ns_counts["unmerged"] = ns_counts.get("unmerged", 0) + 1
                elif letter == "T":
                    ns_counts["modified"] += 1
                else:
                    ns_counts[label] += 1
                ns_items.append(f"{label} {_unquote_git_path(parts[1])}")
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                ns_counts, _head_tail(ns_items) or None)
        return True
    if "--summary" in argv and "diff --git" not in text:
        sm_items = [ln.strip() for ln in text.splitlines()
                    if re.match(r"^(create|delete) mode|^rename \S+ => \S+", ln.strip())]
        sm_counts = {"added": sum(1 for it in sm_items if it.startswith("create")),
                     "modified": sum(1 for it in sm_items if it.startswith("rename")),
                     "deleted": sum(1 for it in sm_items if it.startswith("delete")),
                     "untracked": 0}
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                sm_counts, _head_tail(sm_items) or None)
        return True
    counts = {"added": 0, "modified": 0, "deleted": 0, "untracked": 0}
    items: list[str] = []
    if kind.endswith("/status") or kind == "status":
        section = "tracked"
        for line in text.splitlines():
            if line.startswith("## "):
                # Ветка и ahead/behind меняют решение (например, перед push).
                items.append(line.strip())
                continue
            if line.startswith("# "):
                continue  # заголовки porcelain v2
            stripped = line.strip()
            if stripped in ("Changes to be committed:", "Changes not staged for commit:",
                            "Untracked files:", "Ignored files:"):
                section = ("untracked" if stripped.startswith("Untracked")
                           else "ignored" if stripped.startswith("Ignored") else "tracked")
                continue
            m_long = re.match(
                r"^\s+(modified|new file|deleted|renamed|copied|typechange):\s+(.*)$", line)
            if m_long:
                word = m_long.group(1)
                path = _display_path(m_long.group(2))
                if word == "new file":
                    counts["added"] += 1
                    items.append(f"added {path}")
                elif word == "deleted":
                    counts["deleted"] += 1
                    items.append(f"deleted {path}")
                elif word == "renamed":
                    counts["modified"] += 1
                    items.append(f"renamed {path}")
                elif word == "copied":
                    counts["added"] += 1
                    items.append(f"copied {path}")
                elif word == "typechange":
                    counts["modified"] += 1
                    items.append(f"retyped {path}")
                else:
                    counts["modified"] += 1
                    items.append(f"modified {path}")
                continue
            if section in ("untracked", "ignored") and line[:1].isspace() \
                    and stripped and not stripped.startswith("("):
                if section == "untracked":
                    counts["untracked"] += 1
                    items.append(f"untracked {_unquote_git_path(stripped)}")
                else:
                    items.append(f"ignored {_unquote_git_path(stripped)}")
                continue
            code: str | None = None
            path = ""
            if line[:1] in ("1", "2", "u") and line[1:2] == " ":
                fields = line.split(None, 10 if line[0] == "u" else 8)
                if len(fields) >= 9:
                    code = fields[1]
                    raw_path = fields[-1]
                    if line[0] == "2" and "\t" in raw_path:
                        newp, oldp = raw_path.split("\t", 1)
                        path = f"{_unquote_git_path(oldp)} -> {_unquote_git_path(newp)}"
                    else:
                        path = _display_path(raw_path)
            elif len(line) >= 4 and line[2:3] == " " \
                    and all(c in "MADRCUT?! " for c in line[:2]):
                code, path = line[:2], _display_path(line[3:])
            if code is None:
                continue
            if code == "!!":
                items.append(f"ignored {path}")
            elif "U" in code:
                counts["unmerged"] = counts.get("unmerged", 0) + 1
                items.append(f"unmerged {path}")
            elif code == "??":
                counts["untracked"] += 1
                items.append(f"untracked {path}")
            elif "A" in code:
                counts["added"] += 1
                items.append(f"added {path}")
            elif "C" in code:
                counts["added"] += 1
                items.append(f"copied {path}")
            elif "D" in code:
                counts["deleted"] += 1
                items.append(f"deleted {path}")
            elif "R" in code:
                counts["modified"] += 1
                items.append(f"renamed {path}")
            elif "T" in code:
                counts["modified"] += 1
                items.append(f"retyped {path}")
            elif "M" in code:
                counts["modified"] += 1
                items.append(f"modified {path}")
        items = _head_tail(items)
    else:  # git diff
        current = None
        current_old = ""
        state = "modified"
        plus = minus = 0

        def _diff_paths(rest: str) -> tuple[str, str]:
            if rest.startswith('"'):
                def _take(s: str) -> tuple[str, str]:
                    end = 1
                    while end < len(s):
                        if s[end] == "\\":
                            end += 2
                            continue
                        if s[end] == '"':
                            break
                        end += 1
                    return s[:end + 1], s[end + 1:].strip()

                first, remainder = _take(rest)
                a_path = _unquote_git_path(first)
                b_path = _unquote_git_path(remainder) \
                    if remainder.startswith('"') else remainder
                return (a_path[2:] if a_path.startswith("a/") else a_path,
                        b_path[2:] if b_path.startswith("b/") else b_path)
            if " b/" in rest:
                left, right = rest.split(" b/", 1)
                return (left[2:] if left.startswith("a/") else left, right)
            return rest, rest

        def flush(path: str | None, old: str, p: int, m: int, kind: str) -> None:
            if not path:
                return
            key = {"added": "added", "deleted": "deleted",
                   "copied": "added"}.get(kind, "modified")
            counts[key] += 1
            suffix = f" +{p} -{m}" if (p or m) else ""
            if kind == "renamed":
                items.append(f"renamed {old} -> {path}{suffix}" if old
                             else f"renamed {path}{suffix}")
            elif kind == "copied":
                items.append(f"copied {old} -> {path}{suffix}" if old
                             else f"copied {path}{suffix}")
            elif kind == "retyped":
                items.append(f"retyped {path}{suffix}")
            else:
                items.append(f"{kind} {path}{suffix}")

        for line in text.splitlines():
            if line.startswith("diff --git "):
                flush(current, current_old, plus, minus, state)
                current_old, current = _diff_paths(line[len("diff --git "):])
                state, plus, minus = "modified", 0, 0
            elif line.startswith("new file mode") and current:
                state = "added"
            elif line.startswith("deleted file mode") and current:
                state = "deleted"
            elif line.startswith("rename to ") and current:
                state = "renamed"
            elif line.startswith("copy to ") and current:
                state = "copied"
            elif (line.startswith("old mode") or line.startswith("new mode")) \
                    and current:
                state = "retyped"
            elif line.startswith("+") and not line.startswith("+++"):
                plus += 1
            elif line.startswith("-") and not line.startswith("---"):
                minus += 1
        flush(current, current_old, plus, minus, state)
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
    if re.search(r"(?m)^[0-9a-f]{40} \d+ \d+ \d+$", text):
        # blame --porcelain/--line-porcelain: sha + метаданные + \t<контент>.
        contents: list[str] = []
        pending = ""
        for ln in text.splitlines():
            if re.match(r"^[0-9a-f]{40} ", ln):
                pending = ln.split()[0]
            elif ln.startswith("\t") and pending:
                contents.append(f"{pending[:7]} {ln[1:].strip()}")
                pending = ""
        _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                {"lines": len(contents)}, _head_tail(contents) or None)
        return True
    items: list[str] = []
    diff_lines: list[str] = []
    stat_items: list[str] = []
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
        oneline = re.match(r"^[*|\\/_+ ]*([0-9a-f]{7,40})(?:\s+|\s*\|\s*)(\S.*)$", stripped)
        if oneline:
            flush()
            sha, subject, author = oneline.group(1), oneline.group(2), ""
            continue
        if re.match(r"^ .+ \| \d+ [+-]+$", line):
            stat_items.append(stripped)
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
    if stat_items:
        items = items + _head_tail(stat_items)
    counts: dict[str, int] = {"commits": commits}
    if not commits and items:
        counts = {"lines": len(items)}
    if "diff --git" in text:
        counts["files"] = len(re.findall(r"^diff --git ", text, re.M))
    elif stat_items:
        counts["files"] = len(stat_items)
    blame_lines = sum(1 for ln in text.splitlines()
                      if re.match(r"^[0-9a-f]{7,40} \(", ln.strip()))
    if blame_lines:
        counts = {"lines": blame_lines}
    _finish(doc, "ok" if doc.exit_code == 0 else "failed", counts, items)
    return True


def _ref_list(doc: OutputDoc) -> bool:
    argv = list(doc.argv or ())
    if "branch" in argv and any(t in argv for t in (
            "-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy")):
        return False  # мутирование веток — не инвентарь (явный отказ)
    if "remote" in argv:
        pos = argv.index("remote")
        sub = argv[pos + 1] if pos + 1 < len(argv) else ""
        if sub in ("add", "remove", "rm", "rename", "update", "show",
                   "get-url", "set-url", "prune"):
            return False
    text = _raw(doc)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines and doc.exit_code != 0:
        lines = _error_lines(text)
    if "remote" in argv and "-v" in argv:
        refs = len({ln.split()[0] for ln in lines if ln.split()})
    elif "branch" in argv:
        refs = sum(1 for ln in lines if not re.match(r"^\*?\s*\(", ln))
    else:
        refs = len(lines)
    _finish(doc, "ok" if doc.exit_code == 0 else "failed",
            {"refs": refs}, _head_tail(lines))
    return True


def _push_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    counts = {"updated": 0, "rejected": 0, "new": 0}
    items = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _NOISE_RX.match(stripped) and not re.search(
                r"(?i)\b(error|fatal|declined|denied|failed|rejected)\b", stripped):
            continue
        if "[deleted]" in stripped:
            counts["deleted"] = counts.get("deleted", 0) + 1
            items.append(stripped)
        elif "rejected]" in stripped:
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
        elif re.search(r"(?i)\b(error|fatal|declined|denied|failed)\b", stripped):
            items.append(stripped)  # причина отказа (hook и т.п.)
    if not items and "Everything up-to-date" in text:
        items = ["Everything up-to-date"]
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
    if not items:
        # Длинный статус (`git commit` без индекса): modified/new file/… строки.
        _kindmap = {"modified": "modified", "new file": "added",
                    "deleted": "deleted", "renamed": "modified",
                    "copied": "added", "typechange": "modified"}
        for ln in text.splitlines():
            m_status = re.match(
                r"^\s+(modified|new file|deleted|renamed|copied|typechange):\s+(.*)$", ln)
            if m_status:
                items.append(f"{_kindmap[m_status.group(1)]} {m_status.group(2).strip()}")
        if items and not match:
            counts["files"] = len(items)
    if not items and doc.exit_code != 0:
        items = _error_lines(text) or [ln.strip() for ln in
                                       (doc.stderr_text or "").splitlines()
                                       if ln.strip()][:10]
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
    items = _sorted_counts(per_file)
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
    raw = doc.raw_text or ""
    stripped_raw = raw.strip()
    if stripped_raw.startswith(("[", "{")):
        try:
            parsed = json.loads(stripped_raw)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                    {"objects": len(parsed)}, None)
            return True
        if isinstance(parsed, dict):
            _finish(doc, "ok" if doc.exit_code == 0 else "failed",
                    {"objects": 1}, None)
            return True
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if lines and len(lines) > 1 and re.match(r"^(NAME|CONTAINER)\b", lines[0]):
        lines = lines[1:]  # заголовок таблицы kubectl/docker ps — не объект
    if len(lines) == 1 and re.match(r"^No resources found\b", lines[0]):
        lines = []
    out_items = [ln for ln in lines if not ln.startswith(("#", "$"))]
    err_items = _error_lines(doc.stderr_text or "")
    verdict = "failed" if doc.exit_code != 0 or err_items else "ok"
    if not out_items and doc.exit_code != 0:
        items = err_items
    elif err_items and doc.exit_code == 0:
        items = out_items + err_items[:10]
    else:
        items = out_items
    _finish(doc, verdict, {"objects": len(out_items)}, _head_tail(items))
    return True


def _http_result(doc: OutputDoc) -> bool:
    """HTTP-ответ: код + размер + превью тела.

    Тело — часто и есть цель команды (``curl -s``): без превью агенту
    пришлось бы читать ``stdout`` или повторять запрос (6.20).
    """
    body_text = doc.raw_text or ""
    body_lines = [ln for ln in body_text.splitlines() if ln.strip()]
    code = 0
    marker = re.search(r"(?m)^__MC_HTTP__:(\d{3})$", body_text)
    if marker:
        code = int(marker.group(1))
        body_lines = [ln for ln in body_lines if ln.strip() != marker.group(0)]
    elif len(body_lines) >= 2 and re.fullmatch(r"[1-5]\d\d", body_lines[-1].strip()):
        code = int(body_lines[-1].strip())
        body_lines = body_lines[:-1]
    body_bytes = len("\n".join(body_lines).encode("utf-8", errors="replace"))
    if doc.exit_code != 0 or code >= 400:
        verdict = "failed"
    elif code == 0:
        verdict = "unknown"  # код без -w ненаблюдаем (6.21)
    else:
        verdict = "ok"
    items = _head_tail(body_lines, head=10, tail=10)
    _finish(doc, verdict, {"http_code": code, "bytes": body_bytes},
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
    if doc.exit_code == 0 and lines:
        # Успешный generic-скрипт: содержимое и есть результат (digest);
        # слова error/failed в данных (отчёты) — не провал команды.
        doc.answer_counts = {"lines": len(lines), "errors": len(errors)}
        doc.provenance["content_delivery"] = True
        return False
    # Вердикт — по exit code: слова failed/error в данных (отчёты) — не провал команды.
    verdict = ("failed" if doc.exit_code != 0
               else ("empty" if not lines else "ok"))
    _finish(doc, verdict, {"lines": len(lines), "errors": len(errors)},
            errors or None)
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

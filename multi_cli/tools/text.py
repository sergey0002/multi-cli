"""tools/text.py — текстовые механизмы движка (план 21 B5).

ANSI, шум, JSON-компактификация, head+tail preview. Чистые функции, без I/O.
Движок (``_generic``) и плагины используют этот модуль напрямую.
"""

import json
import re

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)")



def ansi_strip(text: str) -> str:
    return ANSI_RE.sub("", text)


def noise_filter(text: str, patterns: list | None) -> str:
    """Удалить строки-шум по regex-списку (npm WARN и т.п.)."""
    if not patterns:
        return text
    pats = []
    for p in patterns:
        try:
            pats.append(re.compile(p))
        except re.error:
            continue
    if not pats:
        return text
    ends = text.endswith("\n")
    lines = text.split("\n")
    if ends and lines and lines[-1] == "":
        lines = lines[:-1]
    kept = [ln for ln in lines
            if not any(p.search(ln) for p in pats)]
    out = "\n".join(kept)
    if ends and out:
        out += "\n"
    return out


def json_compact(text: str, enabled: bool = True) -> str:
    """Если вывод — один JSON-объект/массив → компактный вид без удаления данных."""
    if not enabled:
        return text
    s = text.strip()
    if not s or s[0] not in "{[":
        return text
    if not is_json(s):
        return text

    # Removing only JSON whitespace outside strings preserves number spelling,
    # precision, duplicate keys and escapes. Parsing and re-serializing would
    # silently change those values (and can turn 1e1000 into Infinity).
    out = []
    in_string = False
    escaped = False
    for ch in s:
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            out.append(ch)
        elif ch not in " \t\r\n":
            out.append(ch)
    return "".join(out)



MAX_JSON_DEPTH = 200


def _nesting_depth(value: str) -> int:
    """Максимальная глубина вложенности [] и {} вне строковых литералов."""
    depth = 0
    deepest = 0
    in_string = False
    escaped = False
    for ch in value:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif ch in "]}":
            depth = max(0, depth - 1)
    return deepest


def is_json(text: str) -> bool:
    """Recognize a complete JSON value, including scalars, but not fragments.

    Чрезмерная вложенность отклоняется явно: на актуальных версиях Python
    json.loads не поднимает RecursionError, и такой вход проходил бы как
    валидный JSON, раздувая дальнейшую обработку.
    """
    value = text.strip()
    if not value:
        return False
    if _nesting_depth(value) > MAX_JSON_DEPTH:
        return False
    def reject_constant(_value):
        raise ValueError("non-standard JSON constant")
    try:
        json.loads(value, parse_constant=reject_constant)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return False
    return True



def preview(text: str, cfg: dict, path: str = "") -> str | None:
    """Head+tail с omitted-маркером (trimhook-формат). None — не резать."""
    min_lines = cfg.get("preview_min_lines", 200)
    lines = text.split("\n") if text else []
    if text.endswith("\n"):
        lines.pop()  # A terminal newline is not an additional source line.
    if len(lines) <= min_lines:
        return None
    head_n = cfg.get("preview_head", 100)
    tail_n = cfg.get("preview_tail", 50)
    omitted = len(lines) - head_n - tail_n
    if omitted <= 0:
        return None
    marker = (f"… [{omitted} lines omitted · "
              f"{head_n}+{tail_n} shown]")
    if path:
        marker += f". Full output: {path}"
    head = lines[:head_n]
    tail = lines[-tail_n:] if tail_n else []
    return "\n".join(head + [marker] + tail)


def stderr_floor(stdout_text: str, stderr_text: str,
                 floor: float, cap_lines: int) -> tuple[str, str]:
    """При объединённом превью: cap делится, но stderr ≥ floor (trimhook).

    Возвращает (stdout_part, stderr_part) — доли cap_lines.
    """
    total = cap_lines
    err_lines = stderr_text.count("\n") + (1 if stderr_text and
                                           not stderr_text.endswith("\n") else 0)
    err_share = max(int(total * floor), min(err_lines, total))
    out_share = max(total - err_share, 0)
    return (preview_lines(stdout_text, out_share),
            preview_lines(stderr_text, err_share))


def preview_lines(text: str, n: int) -> str:
    n = max(0, n)
    if not text:
        return text
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()  # A terminator is not an additional empty source line.
    if len(lines) <= n:
        return text
    half = n // 2
    omitted = len(lines) - n
    marker = f"… [{omitted} lines omitted]"
    tail = n - half
    return "\n".join(lines[:half] + [marker] + (lines[-tail:] if tail else []))


from .base import register

register(ansi_strip)
register(noise_filter)
register(json_compact)
register(is_json)
register(preview)
register(preview_lines)
register(stderr_floor)

__all__ = ["ANSI_RE", "MAX_JSON_DEPTH", "ansi_strip", "noise_filter",
           "json_compact", "is_json", "preview", "preview_lines",
           "stderr_floor", "_nesting_depth"]

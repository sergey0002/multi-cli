"""sed -n 'A,Bp' — окно с явными маркерами границ (план 26 T20)."""
import re

from multi_cli.plugins import Plugin

_CAP = 300
_TAIL = 50
_RANGE = re.compile(r"(\d+|/[^/]+/|\$)\s*,\s*(\d+|/[^/]+/|\$)")


def _ranges(argv: list[str]) -> list[tuple[str, str]]:
    """Диапазоны ``A,B`` из скрипта sed (числа, ``$`` или ``/pat/``).

    Скрипт — первый не-флаговый операнд (или значения -e/--expression);
    имена файлов диапазонами не считаются.
    """
    scripts: list[str] = []
    operands: list[str] = []
    i = 1
    while i < len(argv):
        tok = argv[i]
        if tok.startswith("--expression="):
            scripts.append(tok.split("=", 1)[1])
        elif tok in ("-e", "--expression") and i + 1 < len(argv):
            scripts.append(argv[i + 1])
            i += 1
        elif tok.startswith("-"):
            pass
        else:
            operands.append(tok)
        i += 1
    if not scripts and operands:
        scripts = operands[:1]
    out: list[tuple[str, str]] = []
    for script in scripts:
        single = re.fullmatch(r"(\d+|\$)(?:,(\d+|\$))?p", script.strip())
        if single:
            out.append((single.group(1), single.group(2) or single.group(1)))
            continue
        for match in _RANGE.finditer(script):
            out.append((match.group(1), match.group(2)))
    return out


class ReadSed(Plugin):
    name = "read/sed"
    on_empty = 'ok'
    caption = "sed range window"
    argv_prefix = ("sed",)
    hint = "adjacent window: --read FILE +A 100; context: sed -n 'A-10,B+10p'"

    def transform(self, doc):
        if doc.exit_code != 0:
            return doc                  # ошибка sed — в stderr, окно не строим
        lines = doc.lines
        ranges = _ranges(list(doc.argv or ()))
        headers: list[str] = []
        if ranges:
            if len(ranges) == 1:
                headers.append(f"window: {ranges[0][0]}-{ranges[0][1]}")
            else:
                headers.append(" ".join(
                    f"window {i + 1}: {start}-{end}"
                    for i, (start, end) in enumerate(ranges)))
        headers.append(f"lines: {len(lines)}")
        expected = None
        if len(ranges) == 1 and ranges[0][0].isdigit() and ranges[0][1].isdigit():
            expected = int(ranges[0][1]) - int(ranges[0][0]) + 1
        eof = (not lines or not ranges
               or any(end == "$" for _, end in ranges)
               or (expected is not None and len(lines) < expected))
        headers.append(f"eof: {'yes' if eof else 'no'}")
        capped = len(lines) > _CAP
        if capped:
            omitted = len(lines) - _CAP
            headers.append(f"omitted: {omitted}")
        start = ranges[-1][0] if ranges else ""
        last = ranges[-1][1] if ranges else ""
        if not eof and last.isdigit():
            offset = (_CAP - _TAIL) if capped else len(lines)
            base = int(start) if start.isdigit() else 1
            headers.append(f"next: {base + offset}")
        if capped:
            full = doc.settings.get("stdout_path") or ""
            head_n = _CAP - _TAIL
            marker = (f"… [{omitted} lines omitted"
                      + (f" · full: {full}]" if full else "]"))
            body = lines[:head_n] + [marker] + lines[-_TAIL:]
        else:
            body = lines
        return doc.replace("\n".join(headers + body) + "\n")

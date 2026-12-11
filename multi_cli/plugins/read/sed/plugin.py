"""sed -n 'A,Bp' — окно с явными маркерами границ (план 26 T20)."""
import re

from multi_cli.plugins import Plugin

_CAP = 300
_TAIL = 50
_RANGE = re.compile(r"(\d+|/[^/]+/|\$)\s*,\s*(\d+|/[^/]+/|\$)")


def _ranges(argv: list[str]) -> list[tuple[str, str]]:
    """Диапазоны ``A,B`` из скрипта sed (числа, ``$`` или ``/pat/``)."""
    out: list[tuple[str, str]] = []
    for token in argv:
        if token.startswith("-"):
            continue
        for match in _RANGE.finditer(token):
            out.append((match.group(1), match.group(2)))
    return out


class ReadSed(Plugin):
    name = "read/sed"
    on_empty = 'ok'
    caption = "sed range window"
    argv_prefix = ("sed",)
    hint = "смежное окно: --read FILE +A 100; контекст: sed -n 'A-10,B+10p'"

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
        eof = (not lines or not ranges
               or any(end == "$" for _, end in ranges)
               or any(end.isdigit() and len(lines) < int(end)
                      for _, end in ranges))
        headers.append(f"eof: {'yes' if eof else 'no'}")
        capped = len(lines) > _CAP
        if capped:
            omitted = len(lines) - _CAP
            headers.append(f"omitted: {omitted}")
        start = ranges[-1][0] if ranges else ""
        last = ranges[-1][1] if ranges else ""
        if not eof and last.isdigit():
            offset = _CAP if capped else len(lines)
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

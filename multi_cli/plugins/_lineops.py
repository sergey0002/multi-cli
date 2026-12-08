"""_lineops.py — детерминированный DSL обработки строк (см. formats §3).

Поддерживаемые операции (все — чистые строки/regex, без моделей):
  keep_lines, remove_lines, strip_lines_matching, truncate_line_at,
  dedup (×N), group_by, aggregate, regex_extract, replace,
  head, tail, truncate_bytes, from_marker, on_empty-семантика снаружи.
"""
import re
from typing import Any


def _compile(patterns: list) -> list[re.Pattern]:
    out = []
    for p in patterns or []:
        try:
            out.append(re.compile(p))
        except re.error:
            continue
    return out


def apply_line_ops(text: str, ops: dict[str, Any] | None) -> str:
    """Применить набор операций к text (в порядке фиксированного списка ключей)."""
    if not ops:
        return text
    head = ops.get("head")
    tail = ops.get("tail")
    head_tail_enabled = (isinstance(head, int) and head >= 0 and
                         isinstance(tail, int) and tail >= 0)
    lines = text.split("\n") if text else []
    removed_terminator = text.endswith("\n")
    if removed_terminator:
        # A terminal newline creates a split sentinel, not a source line.
        # Exclude it before every operation, not just group/head/tail.
        lines.pop()
    head_tail_cut = False
    grouped = False

    if ops.get("keep_lines"):
        pats = _compile(ops["keep_lines"])
        if pats:
            lines = [ln for ln in lines if any(p.search(ln) for p in pats)]

    if ops.get("remove_lines"):
        pats = _compile(ops["remove_lines"])
        if pats:
            lines = [ln for ln in lines if not any(p.search(ln) for p in pats)]

    if ops.get("strip_lines_matching"):
        pats = _compile(ops["strip_lines_matching"])
        if pats:
            lines = [ln for ln in lines
                     if not any(p.search(ln) for p in pats)]

    marker = ops.get("from_marker")
    if marker:
        try:
            mre = re.compile(marker)
        except re.error:
            mre = None
        if mre is not None:
            for i, ln in enumerate(lines):
                if mre.search(ln):
                    lines = lines[i:]
                    break
            else:
                lines = []

    limit = ops.get("truncate_line_at")
    if isinstance(limit, int) and limit > 0:
        lines = [ln if len(ln) <= limit else ln[:limit] + " …[cut]"
                 for ln in lines]

    if ops.get("dedup") is True:
        seen: dict[str, int] = {}
        order: list[str] = []
        for ln in lines:
            if ln not in seen:
                seen[ln] = 0
                order.append(ln)
            seen[ln] += 1
        lines = [f"{ln} ×{seen[ln]}" if seen[ln] > 1 else ln
                 for ln in order]

    if ops.get("aggregate"):
        # {name: regex} → "name: count" по каждой группе (snip aggregate)
        agg_lines: list[str] = []
        for name, pat in dict(ops["aggregate"]).items():
            try:
                cre = re.compile(pat)
            except (re.error, TypeError):
                continue
            cnt = sum(1 for ln in lines if cre.search(ln))
            agg_lines.append(f"{name}: {cnt}")
        lines = agg_lines

    if ops.get("group_by"):
        try:
            gre = re.compile(ops["group_by"])
        except re.error:
            gre = None
        if gre is not None:
            grouped = True
            # Keep unmatched lines distinct from a genuine group named
            # "other". Optional capture groups may exist but not participate.
            groups: dict[tuple[bool, str], list[str]] = {}
            order_g: list[tuple[bool, str]] = []
            for ln in lines:
                m = gre.search(ln)
                captured = (m.group(1) if m.re.groups else m.group(0)) if m else None
                key = (captured is None, captured if captured is not None else "other")
                if key not in groups:
                    groups[key] = []
                    order_g.append(key)
                groups[key].append(ln)
            out_g: list[str] = []
            for key in order_g:
                unmatched, label = key
                suffix = " unmatched" if unmatched else ""
                out_g.append(f"{label} ({len(groups[key])}{suffix})")
                out_g.extend(groups[key])
            lines = out_g

    if ops.get("regex_extract"):
        try:
            ere = re.compile(ops["regex_extract"])
        except re.error:
            ere = None
        if ere is not None:
            extracted: list[str] = []
            for ln in lines:
                m = ere.search(ln)
                if m:
                    capture = m.group(1) if m.re.groups else m.group(0)
                    # A regex alternative may match without participating in
                    # its first capture. Keep the whole match, not None.
                    extracted.append(capture if capture is not None else m.group(0))
            lines = extracted

    if ops.get("replace"):
        for rule in ops["replace"] or []:
            if not isinstance(rule, dict):
                continue
            pat = rule.get("from", "")
            rep = rule.get("to", "")
            try:
                rre = re.compile(pat)
            except re.error:
                continue
            lines = [rre.sub(rep, ln) for ln in lines]

    if head_tail_enabled:
        if len(lines) > head + tail and (head or tail):
            lines = lines[:head] + [
                f"… [{len(lines) - head - tail} lines omitted]"
            ] + (lines[-tail:] if tail else [])
            head_tail_cut = True

    result = "\n".join(lines)
    if (removed_terminator and not head_tail_cut and lines
            and not grouped and not ops.get("aggregate")):
        result += "\n"

    tb = ops.get("truncate_bytes")
    if isinstance(tb, int) and tb > 0 and len(result.encode()) > tb:
        raw = result.encode()[:tb]
        # The original string was valid UTF-8 before slicing. Drop only a
        # partial trailing code point instead of inventing U+FFFD, which may
        # also expand the prefix beyond the byte limit.
        result = raw.decode("utf-8", errors="ignore") + "\n…[bytes cut]"

    return result

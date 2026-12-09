"""tools/scan.py — критические строки и символы (план 21 B5).

Единый safety-net: critical/missing_critical/recovery и оглавление символов.
Чистые функции над текстом; файловый I/O остаётся в ``multi_cli.symbols``.
"""

import re
from collections import Counter

CRITICAL_RE = re.compile(
    r"(?i:\b(?:error|errors|failed|failure|fatal|panic|traceback|timeout|timed out"
    r"|fail|err|exception)\b|\bpanicked at\b)"
    r"|\bE[A-Z]{3,}\b"      # errno: EACCES, ERESOLVE
    r"|\bSIG[A-Z]{3,}\b"    # SIGSEGV, SIGKILL
)

# On successful commands, avoid classifying arbitrary prose such as a title
# mentioning "error handling" as a failure. Explicit diagnostic prefixes and
# stderr remain visible; this heuristic is not a guarantee of zero false hits.
SUCCESS_DIAGNOSTIC_RE = re.compile(
    r"^\s*(?:(?:error|ERROR|Error|fatal|FATAL|panic|PANIC|FAIL|FAILED|"
    r"ERR|Traceback|Exception)(?:\b|:|!)|npm\s+ERR!)"
)


def find_success_diagnostics(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln and SUCCESS_DIAGNOSTIC_RE.search(ln)]

RECOVERY_MARKER = "[multi-cli] {n} error line(s) recovered ({m} more omitted)"


def is_critical(line: str) -> bool:
    return bool(CRITICAL_RE.search(line))


def find_critical(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln and is_critical(ln)]


def recovery_append(view_text: str, orig_text: str, cap: int = 20) -> str:
    """Дописать в view критические строки оригинала, которых там нет."""
    view_set = set(view_text.split("\n"))
    missing = [ln for ln in find_critical(orig_text)
               if ln not in view_set]
    if not missing:
        return view_text
    shown = missing[:cap]
    more = len(missing) - len(shown)
    marker = RECOVERY_MARKER.format(n=len(shown), m=more)
    sep = "\n" if view_text and not view_text.endswith("\n") else ""
    return view_text + sep + marker + "\n" + "\n".join(shown)


def missing_critical(view_text: str, orig_text: str) -> list[str]:
    """Critical-строки оригинала, отсутствующие в view (fact-recall)."""
    view_set = set(view_text.split("\n"))
    return [ln for ln in find_critical(orig_text) if ln not in view_set]


def missing_critical_with_sidecar(view_text: str, stdout: str, stderr: str,
                                  sidecar: str, success: bool) -> list[str]:
    """Conservatively verify complete critical lines in view or error sidecar.

    Error sidecars encode repeated identical lines as ``line ×N``. Match the
    exact expected encoding, not substrings; if two different source lines map
    to the same encoding, require one sidecar entry for each before crediting
    either. Every critical line of the original is eligible for credit: what a
    writer chose to store (for example a search plugin keeping all of its match
    lines) is decided when the sidecar is built, while this check only verifies
    that a line really is addressable. ``success`` is accepted for API
    compatibility and no longer narrows eligibility. This is an integrity
    check, not authentication of sidecar bytes.
    """
    original = find_critical(stdout) + find_critical(stderr)
    visible = set(view_text.split("\n"))
    counts = Counter(original)
    encodings: dict[str, list[str]] = {}
    for line, count in counts.items():
        encoded = f"{line} ×{count}" if count > 1 else line
        encodings.setdefault(encoded, []).append(line)
    entries = Counter(sidecar.split("\n"))
    reliable = {line for encoded, lines in encodings.items()
                if entries[encoded] >= len(lines) for line in lines}
    return [line for line in original if line not in visible and line not in reliable]


# --- символы (из symbols.py) ------------------------------

import re

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("def", re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")),
    ("class", re.compile(r"^\s*class\s+(\w+)")),
    ("fn", re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)")),
    ("function", re.compile(r"^\s*(?:export\s+)?function\s+(\w+)")),
    ("const", re.compile(r"^\s*(?:export\s+)?const\s+(\w+)\s*[=:]")),
    ("method", re.compile(
        r"^\s{2,}(?:(?:public|private|protected)\s+)?(?:async\s+)?"
        r"(\w+)\s*\([^)]*\)\s*(?:->[^{]+)?\{")),
]

MAX_ROWS = 5000


def scan_text(path: str, text: str, *, offset: int = 1,
              limit: int | None = None) -> tuple[list[dict], dict]:
    """Scan a snapshot, returning at most MAX_ROWS from a 1-based symbol window."""
    # Match Path.read_text's universal-newline behavior for raw snapshots.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cap = min(MAX_ROWS, limit) if limit is not None else MAX_ROWS
    rows: list[dict] = []
    total = 0
    for i, line in enumerate(text.split("\n"), start=1):
        for kind, pat in PATTERNS:
            m = pat.match(line)
            if m:
                total += 1
                if total >= offset and len(rows) < cap:
                    rows.append({"file": path, "line": i, "kind": kind,
                                 "name": m.group(1)})
                break
    truncated = total > len(rows)
    meta = {
        "total": total,
        "shown": len(rows),
        "truncated": truncated,
        "file": path,
        "hint": (f"{len(rows)} of {total} symbols. Context: --read "
                 f"{path} +<line> 40"),
    }
    return rows, meta


from .base import register

register(is_critical)
register(find_critical)
register(missing_critical)
register(recovery_append)
register(scan_text)

__all__ = ["CRITICAL_RE", "SUCCESS_DIAGNOSTIC_RE", "RECOVERY_MARKER",
           "is_critical", "find_critical", "find_success_diagnostics",
           "recovery_append", "missing_critical",
           "missing_critical_with_sidecar", "PATTERNS", "MAX_ROWS",
           "scan_text"]

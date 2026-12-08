"""_critical.py — единый safety-net: критические строки ошибок.

Один regex на ВСЕ плагины (по образцу token-saver), whole words
(их баг с «Extracting»), CI/CS-разделение. Recovery: критические строки
оригинала, отсутствующие в view, дописываются хвостом с маркером.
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

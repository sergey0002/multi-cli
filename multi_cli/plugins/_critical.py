"""_critical.py — обёртка над ``tools.scan`` (план 21 B5).

Единый safety-net: критические строки ошибок. Реализация — в tools.scan.
"""
from ..tools.scan import (  # noqa: F401
    CRITICAL_RE,
    RECOVERY_MARKER,
    SUCCESS_DIAGNOSTIC_RE,
    find_critical,
    find_success_diagnostics,
    is_critical,
    missing_critical,
    missing_critical_with_sidecar,
    recovery_append,
)

__all__ = ["CRITICAL_RE", "SUCCESS_DIAGNOSTIC_RE", "RECOVERY_MARKER",
           "find_success_diagnostics", "is_critical", "find_critical",
           "recovery_append", "missing_critical",
           "missing_critical_with_sidecar"]

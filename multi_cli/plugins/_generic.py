"""_generic.py — обёртка над ``tools.text`` (план 21 B5).

Исторические имена сохранены для движка и тестов; реализация — в tools.
"""
from ..tools.text import (  # noqa: F401
    ANSI_RE,
    MAX_JSON_DEPTH,
    _nesting_depth,
    ansi_strip,
    is_json,
    json_compact,
    noise_filter,
    preview,
    preview_lines,
    stderr_floor,
)

__all__ = ["ANSI_RE", "MAX_JSON_DEPTH", "ansi_strip", "noise_filter",
           "json_compact", "is_json", "preview", "preview_lines",
           "stderr_floor", "_nesting_depth"]

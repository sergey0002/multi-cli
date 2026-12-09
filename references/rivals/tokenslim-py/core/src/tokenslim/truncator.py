"""Shrink bulky tool outputs (logs, JSON, file dumps) before they hit the model.

Inspired by the token-optimization repos (RTK, Context Mode and friends):
the model rarely needs the full dump — head+tail with an elision marker
preserves nearly all answer quality at a fraction of the tokens.
"""

from __future__ import annotations

import json

from .counter import count_tokens

ELIDED = "...[{} tokens elided]..."
ITEMS_ELIDED = "...[{} more items]"


def truncate_text(text: str, max_tokens: int = 400) -> str:
    """Keep the head and tail of a long string, eliding the middle."""
    n = count_tokens(text)
    if n <= max_tokens or max_tokens < 8:
        return text
    marker = ELIDED.format(n - max_tokens)
    budget = max_tokens - count_tokens(marker)
    chars_per_token = len(text) / max(n, 1)
    half = max(10, int(budget * chars_per_token / 2))
    return text[:half] + "\n" + marker + "\n" + text[-half:]


def truncate_lines(text: str, max_lines: int = 60) -> str:
    """Keep the first and last lines of a long log, eliding the middle."""
    lines = text.splitlines()
    if len(lines) <= max_lines or max_lines < 3:
        return text
    half = max_lines // 2
    elided = len(lines) - 2 * half
    marker = "...[{} lines elided]...".format(elided)
    return "\n".join(lines[:half] + [marker] + lines[-half:])


def truncate_json(obj, max_items: int = 20, max_str: int = 600):
    """Recursively trim long arrays and strings inside parsed JSON objects.

    Dict keys are all kept (cheap, high signal); only bulky values shrink.
    """
    if isinstance(obj, str):
        return truncate_text(obj, max_str)
    if isinstance(obj, list):
        if len(obj) > max_items:
            head = [truncate_json(x, max_items, max_str) for x in obj[:max_items]]
            return head + [ITEMS_ELIDED.format(len(obj) - max_items)]
        return [truncate_json(x, max_items, max_str) for x in obj]
    if isinstance(obj, dict):
        return {k: truncate_json(v, max_items, max_str) for k, v in obj.items()}
    return obj


def dump_compact(obj, max_items: int = 20, max_str: int = 600) -> str:
    """Trim then serialize JSON without pretty-printing (indentation is
    pure token waste — usually 30-60% of a pretty-printed payload)."""
    return json.dumps(truncate_json(obj, max_items, max_str), separators=(",", ":"), ensure_ascii=False)

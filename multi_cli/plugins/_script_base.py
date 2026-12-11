"""Общие помощники generic-скриптов (план 26 T01–T04)."""
from __future__ import annotations

import re

def error_lines(text: str) -> list[str]:
    """Единый словарь ошибок с билдерами (заголовок digest == counts в ответе)."""
    from ._answers import _error_lines
    return _error_lines(text or "")


def script_digest(doc) -> str:
    """Окно stdout/stderr с фактом-заголовком ``lines/errors``."""
    text = doc.text or ""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    errors = error_lines(text)
    digest = doc.head_tail(100, 20)
    return f"lines: {len(lines)} errors: {len(errors)}\n" + (digest.text or "")

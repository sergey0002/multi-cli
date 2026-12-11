"""Общие помощники generic-скриптов (план 26 T01–T04)."""
from __future__ import annotations

import re

_ERROR = re.compile(r"(?i)\b(error|fatal|panic|exception|traceback)\b")


def error_lines(text: str) -> list[str]:
    out: list[str] = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped and _ERROR.search(stripped) and stripped not in out:
            out.append(stripped)
            if len(out) >= 20:
                break
    return out


def script_digest(doc) -> str:
    """Окно stdout/stderr с фактом-заголовком ``lines/errors``."""
    text = doc.text or ""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    errors = error_lines(text)
    digest = doc.head_tail(100, 20)
    return f"lines: {len(lines)} errors: {len(errors)}\n" + (digest.text or "")

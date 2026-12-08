"""_state.py — state_machine: порядок правил «найти маркер → применить ops».

Манифест (YAML):
  state_machine:
    - when: "^=== FAILURES ==="   # regex; первый сработавший применяется
      ops: {from_marker: "...", keep_lines: [...]}
    - when: "..."                  # дальше по списку
      ops: {...}
Работает на text; если ни одно не сработало — text без изменений.
"""
import re
from typing import Any

from ._lineops import apply_line_ops


def run_state_machine(text: str,
                      rules: list[dict] | None) -> tuple[str, bool]:
    """Вернуть (text, fired): fired=True, если первое правило сработало."""
    if not rules:
        return text, False
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        when = rule.get("when")
        if not isinstance(when, str):
            continue
        try:
            wre = re.compile(when, re.M)
        except re.error:
            continue
        if wre.search(text):
            return apply_line_ops(text, rule.get("ops") or {}), True
    return text, False

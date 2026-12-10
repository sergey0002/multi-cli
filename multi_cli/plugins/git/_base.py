"""Общий базовый класс git-плагинов (наследник Plugin, D1).

Заменяет ``extends: git/_parent``: общие операции — атрибуты и ``transform``.
"""
from __future__ import annotations

from multi_cli.plugins import Plugin


class GitPlugin(Plugin):
    """git-плагин: пустые строки убраны, строки обрезаны до ``truncate``."""

    truncate = 300

    def transform(self, doc):
        doc = doc.strip_lines("^$")
        if self.truncate:
            doc = doc.truncate_lines(self.truncate)
        return doc

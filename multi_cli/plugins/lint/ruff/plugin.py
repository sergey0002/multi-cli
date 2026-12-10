"""ruff — группировка по файлам + счётчик ошибок (counts-first)."""
from multi_cli.plugins import Plugin


class Ruff(Plugin):
    name = "lint/ruff"
    on_empty = 'ok'
    handles_failure = True
    answers = "verdict_failures"
    caption = "ruff findings grouped by file"
    argv_prefix = ("ruff",)
    always_view = True
    hint = "автофикс: ruff check --fix; только ошибки: ruff check --select E9,F"
    hint_ok = "lint clean — do NOT read stdout/view."

    def transform(self, doc):
        return doc.group_by_lines(r"^([^:]+):").truncate_lines(300)

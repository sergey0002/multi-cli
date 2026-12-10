"""mypy — группировка по файлам."""
from multi_cli.plugins import Plugin


class Mypy(Plugin):
    name = "lint/mypy"
    on_empty = 'warn'
    handles_failure = True
    answers = "verdict_failures"
    caption = "mypy findings grouped by file"
    argv_prefix = ("mypy",)
    always_view = True
    hint = "strict: mypy --strict; автофикс типов: mypy --follow-imports"
    hint_ok = "type check clean — do NOT read stdout/view."

    def transform(self, doc):
        return doc.group_by_lines(r"^([^:]+):").truncate_lines(300)

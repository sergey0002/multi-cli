"""eslint — группировка по файлам."""
from multi_cli.plugins import Plugin


class Eslint(Plugin):
    name = "lint/eslint"
    on_empty = 'ok'
    handles_failure = True
    answers = "verdict_failures"
    caption = "eslint findings grouped by file"
    argv_prefix = ("eslint",)
    always_view = True
    hint = "фикс: eslint --fix; правило: eslint --rule"
    hint_ok = "lint clean — do NOT read stdout/view."

    def transform(self, doc):
        return doc.group_by_lines(r"^(\S+\.[cm]?[jt]sx?)").truncate_lines(300)

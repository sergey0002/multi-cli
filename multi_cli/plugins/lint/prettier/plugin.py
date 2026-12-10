"""prettier --check → только список файлов."""
from multi_cli.plugins import Plugin


class Prettier(Plugin):
    name = "lint/prettier"
    on_empty = 'ok'
    handles_failure = True
    answers = "verdict_failures"
    caption = "prettier formatting check"
    argv_prefix = ("prettier",)
    always_view = True
    hint = "формат: prettier --write ."
    hint_ok = "format check clean — do NOT read stdout/view."

    def transform(self, doc):
        return doc.remove_lines(r"^Checking formatting", r"^\s*$").truncate_lines(300)

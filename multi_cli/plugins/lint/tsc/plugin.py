"""tsc — группировка по файлам."""
from multi_cli.plugins import Plugin


class Tsc(Plugin):
    name = "lint/tsc"
    on_empty = 'ok'
    handles_failure = True
    answers = "verdict_failures"
    caption = "typescript findings grouped by file"
    argv_prefix = ("tsc",)
    always_view = True
    hint = "-watch: tsc --noEmit -w; single file: tsc --noEmit file.ts"
    hint_ok = "status: ok; answer: view; type check: clean"

    def transform(self, doc):
        return doc.group_by_lines(r"^([^:(]+)\(").truncate_lines(300)

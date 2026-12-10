"""gh run view — отдельный прогон, не список: без проекции."""
from multi_cli.plugins import Plugin


class GhRunView(Plugin):
    name = "gh/run-view"
    on_empty = 'warn'
    answers = "inventory"
    caption = "gh run view hint"
    argv_prefix = ("gh", "run", "view")
    hint = "логи упавших задач: gh run view <id> --log-failed; полный вывод: stdout.path"
    hint_ok = "run inspected — do NOT read stdout unless a job failed."

    def transform(self, doc):
        return doc

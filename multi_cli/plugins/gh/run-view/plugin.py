"""gh run view — отдельный прогон, не список: без проекции."""
from multi_cli.plugins import Plugin


class GhRunView(Plugin):
    name = "gh/run-view"
    argv_prefix = ("gh", "run", "view")
    hint = "логи упавших задач: gh run view <id> --log-failed; полный вывод: stdout.path"

    def transform(self, doc):
        return doc

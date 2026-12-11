"""gh run list — полный список прогонов (без preview-обрезки)."""
from multi_cli.plugins import Plugin


class GhRun(Plugin):
    name = "gh/run"
    on_empty = 'ok'
    answers = "inventory"
    caption = "gh run list digest"
    argv_prefix = ("gh", "run", "list")
    always_view = True
    preview = False
    noise_lines = []
    hint = "logs: gh run view <id> --log; retry: gh run rerun <id>"

    def transform(self, doc):
        return doc

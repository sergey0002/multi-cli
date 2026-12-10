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
    hint = "логи: gh run view <id> --log; ретрай: gh run rerun <id>"

    def transform(self, doc):
        return doc

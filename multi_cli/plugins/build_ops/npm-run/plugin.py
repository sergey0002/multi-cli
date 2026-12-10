"""npm run — результат сборки без WARN."""
from multi_cli.plugins import Plugin


class NpmRun(Plugin):
    name = "build/npm-run"
    on_empty = 'warn'
    streams = "both"
    answers = "verdict_failures"
    caption = "npm run output digest"
    argv_prefix = ("npm", "run")
    always_view = True
    hint = "доступные скрипты: npm run"

    def transform(self, doc):
        return doc.remove_lines(r"^npm WARN", r"^\s*$").truncate_lines(300)

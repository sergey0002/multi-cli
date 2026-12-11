"""cargo clippy — группировка по файлам, свой префикс."""
from multi_cli.plugins import Plugin


class Clippy(Plugin):
    name = "lint/clippy"
    on_empty = 'warn'
    handles_failure = True
    streams = "both"
    answers = "verdict_failures"
    caption = "cargo clippy findings"
    argv_prefix = ("cargo", "clippy")
    always_view = True
    hint = "fix: cargo clippy --fix; all targets: cargo clippy -- -D warnings"
    hint_ok = "status: ok; answer: view; clippy: clean"

    def transform(self, doc):
        return doc.group_by_lines(r"^([^:]+):").truncate_lines(300)

"""cargo — общий вывод без progress-шума."""
from multi_cli.plugins import Plugin


class Cargo(Plugin):
    name = "build/cargo"
    on_empty = 'warn'
    streams = "both"
    answers = "verdict_failures"
    caption = "cargo build progress digest"
    argv_prefix = ("cargo",)
    hint = "подкоманды: build/test/check/run/clippy"

    def transform(self, doc):
        return doc.remove_lines(r"^\s+Compiling ", r"^\s+Finished ",
                                r"^\s*$").truncate_lines(300)

"""cargo — общий вывод без progress-шума."""
from multi_cli.plugins import Plugin


class Cargo(Plugin):
    name = "build/cargo"
    on_empty = 'warn'
    streams = "both"
    answers = "verdict_failures"
    caption = "cargo build progress digest"
    argv_prefix = ("cargo",)
    hint = "subcommands: build/test/check/run/clippy"

    def transform(self, doc):
        argv = list(doc.argv or ())
        sub = argv[1] if len(argv) > 1 else ""
        if sub not in ("build", "check", "clippy", "test"):
            # tree/run/…: вывод программы — сам результат, не вердикт сборки.
            doc.provenance["content_delivery"] = True
            doc.answer_counts = {"lines": len(
                [ln for ln in (doc.raw_text or "").splitlines() if ln.strip()])}
            return doc
        return doc.remove_lines(r"^\s+Compiling ", r"^\s+Finished ",
                                r"^\s*$").truncate_lines(300)

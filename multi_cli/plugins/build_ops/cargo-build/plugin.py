"""cargo build — ошибки компиляции целиком, без progress-шума."""
from multi_cli.plugins import Plugin


class CargoBuild(Plugin):
    name = "build/cargo-build"
    on_empty = 'warn'
    handles_failure = True
    streams = "both"
    answers = "verdict_failures"
    caption = "cargo build errors"
    argv_prefix = ("cargo", "build")
    always_view = True
    hint = "release: cargo build --release; dependencies: cargo tree"

    def transform(self, doc):
        if doc.has(r"^(warning|error)(\[|:|s)"):
            return doc.cut_from_marker(r"^(warning|error)")
        return doc.remove_lines(r"^\s+Compiling ", r"^\s+Finished ",
                                r"^\s+Blocking ", r"^\s*$").truncate_lines(300)

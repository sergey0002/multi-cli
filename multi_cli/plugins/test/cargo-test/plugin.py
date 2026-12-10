"""cargo test — только результаты тестов, без компиляционного шума."""
from multi_cli.plugins import Plugin


class CargoTest(Plugin):
    name = "test/cargo-test"
    on_empty = 'warn'
    handles_failure = True
    streams = "both"
    answers = "verdict_failures"
    caption = "cargo test failures and summary"
    argv_prefix = ("cargo", "test")
    always_view = True
    hint = "один тест: cargo test <name>; nocapture: cargo test -- --nocapture"
    hint_ok = "tests passed — do NOT read stdout/view; nothing to inspect."

    def transform(self, doc):
        if doc.has(r"^failures:"):
            return doc.cut_from_marker(r"^failures:")
        return doc.remove_lines(r"^\s*$", r"^\s+Compiling ", r"^\s+Finished ",
                                r"^\s+Running ").truncate_lines(300)

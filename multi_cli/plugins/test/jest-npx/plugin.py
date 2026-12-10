"""npx jest — тот же digest, другой префикс."""
from multi_cli.plugins import Plugin


class JestNpx(Plugin):
    name = "test/jest-npx"
    on_empty = 'warn'
    handles_failure = True
    answers = "verdict_failures"
    caption = "npx jest digest"
    argv_prefix = ("npx", "jest")
    always_view = True
    hint = "паттерн: jest -t <name>; watch: jest --watch"
    hint_ok = "tests passed — do NOT read stdout/view; nothing to inspect."

    def transform(self, doc):
        if doc.has(r"^FAIL "):
            return doc.cut_from_marker(r"^FAIL ")
        return doc.remove_lines(r"^\s*$", r"^PASS ").truncate_lines(300)

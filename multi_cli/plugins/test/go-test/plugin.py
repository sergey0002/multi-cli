"""go test — только ok/FAIL/--- строки + падения."""
from multi_cli.plugins import Plugin


class GoTest(Plugin):
    name = "test/go-test"
    on_empty = 'warn'
    handles_failure = True
    answers = "verdict_failures"
    caption = "go test failures and summary"
    argv_prefix = ("go", "test")
    always_view = True
    hint = "пакет: go test ./pkg/...; verbose: go test -v"
    hint_ok = "tests passed — do NOT read stdout/view; nothing to inspect."

    def transform(self, doc):
        if doc.has(r"^--- FAIL:"):
            return doc.cut_from_marker(r"^--- FAIL:")
        return doc.keep_lines(r"^(ok|FAIL|---|\?\s)").truncate_lines(300)

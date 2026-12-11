"""node --test — TAP/spec/dot summary + падения (план 26 T09)."""
from multi_cli.plugins import Plugin


class TestNodeTest(Plugin):
    name = "test/node-test"
    argv_prefix = ("node", "--test")
    answers = "verdict_failures"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "node test summary and failures"
    hint = "full report: stdout.path; single test: --test-name-pattern"
    hint_ok = "status: ok; answer: view; tests: passed"

    def transform(self, doc):
        # Падения: не ok + diagnostic + итоговая сводка (# tests/# pass/…).
        if doc.has(r"^not ok "):
            return (doc.cut_from_marker(r"^not ok ")
                       .truncate_lines(300))
        # Успех: убрать dot-прогресс, оставить сводку.
        return (doc.remove_lines(r"^\.+$", r"^\s*$")
                   .truncate_lines(300))

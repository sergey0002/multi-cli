"""python -m unittest — summary + падения (план 26 T05)."""
from multi_cli.plugins import Plugin


class TestUnittest(Plugin):
    name = "test/unittest"
    argv_prefix = ("*", "-m", "unittest")
    answers = "verdict_failures"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "unittest summary and failures"
    hint = "подробно: -v; один тест: python -m unittest module.Class.test"
    hint_ok = "tests passed; no output to inspect"

    def transform(self, doc):
        # Падения: блоки FAIL:/ERROR: + traceback head + итог (Ran/FAILED).
        if doc.has(r"^(FAIL|ERROR):"):
            return doc.cut_from_marker(r"^(FAIL|ERROR):").truncate_lines(300)
        # Успех: убрать точки прогресса и пустые строки, оставить Ran/OK.
        return (doc.remove_lines(r"^\.+$", r"^\s*$")
                   .truncate_lines(300))

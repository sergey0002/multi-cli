"""python -m pytest / python3 -m pytest — тот же digest, другой префикс."""
from multi_cli.plugins import Plugin


class PytestModule(Plugin):
    name = "test/pytest-module"
    on_empty = 'warn'
    handles_failure = True
    streams = "both"
    answers = "verdict_failures"
    caption = "python -m pytest digest"
    argv_prefix = ("*", "-m", "pytest")
    always_view = True
    hint = "single test: pytest -k <name>; full output: stdout.path; short traceback: pytest --tb=short"
    hint_ok = "status: ok; answer: view; tests: passed"

    def transform(self, doc):
        if doc.has(r"^=+ FAILURES =+"):
            return doc.cut_from_marker(r"^=+ FAILURES =+")
        if doc.has(r"^_{5,} .+ _{5,}$"):
            return doc.cut_from_marker(r"^_{5,}")
        return (doc.remove_lines(r"^[.FSEXpP]+$", r"^\s*$",
                                 r"^(platform|rootdir|collected|plugins|configfile|metadata):")
                   .truncate_lines(300))

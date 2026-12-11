"""git ls-files — список путей, без answer (D4; план 26 T13)."""
from multi_cli.plugins import Plugin

_CAP = 300


class GitLsFiles(Plugin):
    name = "git/ls-files"
    argv_prefix = ("git", "ls-files")
    answers = None
    streams = "both"
    handles_failure = False
    on_empty = "warn"
    caption = "git ls-files path list"
    hint = "full list: stdout.path; modified: git ls-files --modified"
    hint_ok = "status: ok; answer: view; paths: listed"

    def transform(self, doc):
        lines = [ln for ln in doc.lines if ln.strip()]
        if len(lines) <= _CAP:
            return doc
        omitted = len(lines) - _CAP
        return doc.replace("\n".join(lines[:_CAP]
                                    + [f"… [{omitted} paths omitted]"]) + "\n")

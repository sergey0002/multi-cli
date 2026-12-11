"""git diff — не менять команду; lockfile-blocks суммируются отдельно."""
from multi_cli.plugins.git._base import GitPlugin


class GitDiff(GitPlugin):
    name = "git/diff"
    on_empty = 'ok'
    answers = "change_set"
    caption = "git diff hunks with lockfile summary"
    argv_prefix = ("git", "diff")
    hint = "stat: git diff --stat; stage: git add -p; full: stdout.path"
    hint_ok = "status: ok; answer: view; changes: none"

    def transform(self, doc):
        doc = doc.remove_lines(r"^index [0-9a-f]{6,}\.")
        doc = doc.strip_lines("^$")
        return doc.truncate_lines(300)

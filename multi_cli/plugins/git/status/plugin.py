"""git status — группировка по XY-кодам, компактный путь."""
from multi_cli.plugins.git._base import GitPlugin


class GitStatus(GitPlugin):
    name = "git/status"
    on_empty = 'ok'
    answers = "change_set"
    caption = "git status grouped by XY code"
    argv_prefix = ("git", "status")
    always_view = True   # grouped-список нужен всегда, даже если длиннее
    preview = False      # пути должны выжить целиком (fact-recall)
    defaults = {"args": ["--porcelain=v1", "-b"],
                "skip_if_present": ["--short", "--long", "--branch",
                                    "--porcelain", "-sb", "-s", "-b"]}
    truncate = 0         # pathnames are facts; never inherit truncation
    hint = "XY: ' M' modified, 'A ' staged, '??' untracked. Stage: git add <path>"

    def transform(self, doc):
        doc = doc.strip_lines("^$")
        return doc.group_by_lines(r"^(..)")

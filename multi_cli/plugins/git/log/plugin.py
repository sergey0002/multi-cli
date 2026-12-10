"""git log — дефолт -n 10, нормализация author (без email)."""
from multi_cli.plugins.git._base import GitPlugin


class GitLog(GitPlugin):
    name = "git/log"
    on_empty = 'ok'
    answers = "history"
    caption = "git log commits without emails"
    argv_prefix = ("git", "log")
    defaults = {"args": ["-n", "10"], "skip_if_present": ["-n", "--max-count"]}
    env = {"GIT_PAGER": "cat"}
    hint = "граф: git log --graph; полный диапазон: git log -n 50"

    def transform(self, doc):
        doc = doc.strip_lines("^$")
        doc = doc.truncate_lines(300)
        return doc.replace_lines((r" <[^>]+>", ""), (r"^Date:\s+", "Date: "))

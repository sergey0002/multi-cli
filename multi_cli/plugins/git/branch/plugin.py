"""git branch — список веток одной колонкой, без remote-дублей шума."""
from multi_cli.plugins.git._base import GitPlugin


class GitBranch(GitPlugin):
    name = "git/branch"
    on_empty = 'ok'
    answers = "ref_list"
    caption = "git branch list"
    argv_prefix = ("git", "branch")
    truncate = 0  # branch names and format output must remain intact
    hint = "создать: git switch -c <name>; удалить: git branch -d <name>"

    def transform(self, doc):
        doc = doc.strip_lines("^$")
        return doc.replace_lines((r"^\s+", ""))

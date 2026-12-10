"""git commit — показать summary целиком (пути в create mode сохраняются)."""
from multi_cli.plugins.git._base import GitPlugin


class GitCommit(GitPlugin):
    name = "git/commit"
    argv_prefix = ("git", "commit")
    hint = "amend: git commit --amend; push: git push"

"""git stash — короткий список, без шума."""
from multi_cli.plugins.git._base import GitPlugin


class GitStash(GitPlugin):
    name = "git/stash"
    argv_prefix = ("git", "stash")
    hint = "применить: git stash pop; список: git stash list"

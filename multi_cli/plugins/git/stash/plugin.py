"""git stash — короткий список, без шума."""
from multi_cli.plugins.git._base import GitPlugin


class GitStash(GitPlugin):
    name = "git/stash"
    on_empty = 'ok'
    answers = "change_set"
    caption = "git stash summary"
    argv_prefix = ("git", "stash")
    hint = "применить: git stash pop; список: git stash list"

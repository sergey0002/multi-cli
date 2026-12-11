"""git add — молчит при успехе (on_empty), ошибки остаются в stderr."""
from multi_cli.plugins.git._base import GitPlugin


class GitAdd(GitPlugin):
    name = "git/add"
    answers = "change_set"
    caption = "git add result"
    argv_prefix = ("git", "add")
    truncate = 300
    on_empty = {"policy": "message",
               "message": "git add completed (no stdout)"}
    hint = "check: git status; undo staged: git restore --staged <path>"

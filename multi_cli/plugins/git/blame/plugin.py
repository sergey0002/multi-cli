"""git blame — длинные строки режем до 200 (per-line cap)."""
from multi_cli.plugins.git._base import GitPlugin


class GitBlame(GitPlugin):
    name = "git/blame"
    on_empty = 'warn'
    answers = "history"
    caption = "git blame lines"
    argv_prefix = ("git", "blame")
    truncate = 200
    hint = "автор одной строки: git blame -L N,N <file>"

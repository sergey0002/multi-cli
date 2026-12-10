"""git remote — только имена/URL, без заголовков."""
from multi_cli.plugins.git._base import GitPlugin


class GitRemote(GitPlugin):
    name = "git/remote"
    on_empty = 'ok'
    answers = "ref_list"
    caption = "git remote list"
    argv_prefix = ("git", "remote")
    truncate = 0  # URLs are facts; override the inherited truncation
    hint = "добавить: git remote add <name> <url>"

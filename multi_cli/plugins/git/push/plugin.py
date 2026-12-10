"""git push — вырезать progress/refs, оставить результат и ошибки."""
from multi_cli.plugins.git._base import GitPlugin


class GitPush(GitPlugin):
    name = "git/push"
    on_empty = {"policy": "message", "message": 'push completed (no stdout)'}
    answers = "push_result"
    caption = "git push result lines"
    argv_prefix = ("git", "push")
    hint = "force-with-lease: git push --force-with-lease; remote: git remote -v"

    def transform(self, doc):
        doc = doc.keep_lines(r"-> |rejected|error|fatal|Everything|Updates|up-to-date|\[new")
        doc = doc.strip_lines("^$")
        return doc.truncate_lines(300)

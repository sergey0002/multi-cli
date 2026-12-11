"""git show — компактно: index-шум убран, окно 80+20."""
from multi_cli.plugins.git._base import GitPlugin


class GitShow(GitPlugin):
    name = "git/show"
    on_empty = 'warn'
    answers = "history"
    caption = "git show head and tail"
    argv_prefix = ("git", "show")
    hint = "только имена файлов: git show --stat; конкретный файл: git show <rev>:<path>"

    def transform(self, doc):
        argv = list(doc.argv or ())
        # `git show REV:PATH` — содержимое файла, а не история коммита:
        # digest остаётся, history-ответ не строится (план 26 T25).
        if any(":" in token for token in argv[2:] if not token.startswith("-")):
            doc.provenance["content_delivery"] = True
        doc = doc.remove_lines(r"^index [0-9a-f]{6,}\.")
        doc = doc.strip_lines("^$")
        return doc.head_tail(80, 20)

"""gh pr — проекция: номера/статусы без таблицы."""
from multi_cli.plugins import Plugin


class GhPr(Plugin):
    name = "gh/pr"
    on_empty = 'ok'
    answers = "inventory"
    caption = "gh pr list digest"
    argv_prefix = ("gh", "pr")
    always_view = True
    hint = "создать: gh pr create; проверки: gh pr checks"

    def transform(self, doc):
        return doc.keep_lines(r"^#?\d", r"^(OPEN|MERGED|CLOSED|DRAFT)",
                              r"^TITLE|^STATE").truncate_lines(240)

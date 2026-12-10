"""find — пути без строк, cap окном."""
from multi_cli.plugins import Plugin


class SearchFind(Plugin):
    name = "search/find"
    on_empty = 'ok'
    streams = "both"
    caption = "find results preview"
    argv_prefix = ("find",)
    preview_min_lines = 150
    preview_head = 120
    preview_tail = 30
    hint = "по содержимому: rg <pat> <dir>; только каталоги: find D -type d"

    def transform(self, doc):
        return doc.truncate_lines(240)

"""tree — группировка по глубине уже в выводе, только cap."""
from multi_cli.plugins import Plugin


class SearchTree(Plugin):
    name = "search/tree"
    on_empty = 'ok'
    streams = "both"
    caption = "tree preview"
    argv_prefix = ("tree",)
    preview_min_lines = 150
    preview_head = 120
    preview_tail = 30
    hint = "по содержимому: multi-search PATTERN --root DIR"

    def transform(self, doc):
        return doc.truncate_lines(240)

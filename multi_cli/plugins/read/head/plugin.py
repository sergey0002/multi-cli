"""head — окно 100 без хвоста."""
from multi_cli.plugins import Plugin


class ReadHead(Plugin):
    name = "read/head"
    on_empty = 'ok'
    caption = "first lines window"
    argv_prefix = ("head",)
    preview_min_lines = 100
    preview_head = 100
    preview_tail = 0
    hint = "дальше: tail -n +101 FILE или --read FILE +101 100"

    def transform(self, doc):
        return doc.truncate_lines(300)

"""head — окно 100 без хвоста; binary не режется по строкам."""
from multi_cli.plugins import Plugin
from multi_cli.plugins.read.cat.plugin import _is_binary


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
        if doc.is_json or _is_binary(doc) or doc.exit_code != 0:
            return doc
        return doc.truncate_lines(300)

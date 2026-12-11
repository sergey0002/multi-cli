"""nl — окно 120+30."""
from multi_cli.plugins import Plugin


class ReadNl(Plugin):
    name = "read/nl"
    on_empty = 'ok'
    caption = "numbered lines window"
    argv_prefix = ("nl",)
    preview_min_lines = 150
    preview_head = 120
    preview_tail = 30
    hint = "window: --read FILE +off lim"

    def transform(self, doc):
        return doc.truncate_lines(300)

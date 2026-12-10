"""cat — окно 100+20 с omitted-маркером."""
from multi_cli.plugins import Plugin


class ReadCat(Plugin):
    name = "read/cat"
    on_empty = 'ok'
    caption = "file content window"
    argv_prefix = ("cat",)
    preview_min_lines = 100
    preview_head = 100
    preview_tail = 20
    hint = "окно целиком: --read FILE +1 100; ниже: --read FILE +121 100"

    def transform(self, doc):
        if doc.is_json:            # однострочный JSON нельзя резать построчно
            return doc
        return doc.truncate_lines(300)

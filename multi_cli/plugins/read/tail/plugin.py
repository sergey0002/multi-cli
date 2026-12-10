"""tail — хвост файла, хинт на начало."""
from multi_cli.plugins import Plugin


class ReadTail(Plugin):
    name = "read/tail"
    on_empty = 'ok'
    caption = "last lines"
    argv_prefix = ("tail",)
    hint = "начало файла: head -n 100 FILE"

    def transform(self, doc):
        return doc.truncate_lines(300)

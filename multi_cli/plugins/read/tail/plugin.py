"""tail — хвост файла, хинт на начало; tail -f — поток, не digest."""
from multi_cli.plugins import Plugin
from multi_cli.plugins.read.cat.plugin import _is_binary


class ReadTail(Plugin):
    name = "read/tail"
    on_empty = 'ok'
    caption = "last lines"
    argv_prefix = ("tail",)
    hint = "file start: head -n 100 FILE"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if any(a.startswith("--follow")
               or (a.startswith("-") and not a.startswith("--")
                   and ("f" in a[1:] or "F" in a[1:]))
               for a in argv):
            # Поток не завершается —digest окном невозможен (6.27).
            return doc.refuse("tail -f is a stream")
        if _is_binary(doc) or doc.exit_code != 0:
            return doc
        return doc.truncate_lines(300)

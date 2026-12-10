"""sed -n 'A,Bp' — диапазон уже готов, хинт на соседние окна."""
from multi_cli.plugins import Plugin


class ReadSed(Plugin):
    name = "read/sed"
    on_empty = 'ok'
    caption = "sed range window"
    argv_prefix = ("sed",)
    hint = "смежное окно: --read FILE +A 100; контекст: sed -n 'A-10,B+10p'"

    def transform(self, doc):
        return doc.truncate_lines(300)

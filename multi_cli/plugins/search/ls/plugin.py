"""ls — короткий список без длинных строк."""
from multi_cli.plugins import Plugin


class SearchLs(Plugin):
    name = "search/ls"
    on_empty = 'ok'
    streams = "both"
    caption = "directory listing preview"
    argv_prefix = ("ls",)
    preview_min_lines = 150
    preview_head = 120
    preview_tail = 30
    hint = ("Пакетный текстовый поиск: multi-search --root DIR --include 'GLOB' "
            "--pattern REGEX. Он возвращает дерево по умолчанию; "
            "--files-with-matches и --count дают компактные списки. "
            "Для структуры каталогов используй tree, если он доступен.")

    def transform(self, doc):
        return doc.truncate_lines(240)

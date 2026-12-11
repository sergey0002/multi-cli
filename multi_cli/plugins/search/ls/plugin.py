"""ls — короткий список; ``-l``/``-la`` — парсер длинного листинга."""
from multi_cli.plugins import Plugin

_LONG = {"-l", "-la", "-al", "-lh", "-lha"}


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
        argv = list(doc.argv or ())
        if any(token in _LONG for token in argv):
            from multi_cli.plugins import _pyplugin
            cls = _pyplugin.PLUGINS.get("search/ls-la")
            if cls is not None:            # dirs/files/links/bytes (6.17–6.26)
                return _pyplugin._instantiate(cls, {}).transform(doc)
        return doc.truncate_lines(240)

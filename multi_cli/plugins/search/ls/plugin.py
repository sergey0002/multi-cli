"""ls — короткий список; ``-l``/``-la`` — парсер длинного листинга."""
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
    hint = "text search: multi-search --root DIR --include 'GLOB' --pattern REGEX; default: tree; compact lists: --files-with-matches, --count; directory structure: tree"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if any(t.startswith("-") and not t.startswith("--") and "l" in t[1:]
               for t in argv):
            from multi_cli.plugins import _pyplugin
            cls = _pyplugin.PLUGINS.get("search/ls-la")
            if cls is not None:            # dirs/files/links/bytes (6.17–6.26)
                return _pyplugin._instantiate(cls, {}).transform(doc)
        return doc.truncate_lines(240)

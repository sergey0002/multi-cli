"""rg — та же логика, что grep; ранжирование — за multi-search."""
from multi_cli.plugins import Plugin
from multi_cli.plugins.search.grep.plugin import _cap


class SearchRg(Plugin):
    name = "search/rg"
    on_empty = 'ok'
    streams = "both"
    caption = "ripgrep matches grouped by file"
    argv_prefix = ("rg",)
    always_view = True
    preview_min_lines = 120
    preview_head = 100
    preview_tail = 30
    hint = "narrow: -w, --type, -g '!*test*'; tree with rerank: multi-search PATTERN"

    def transform(self, doc):
        if doc.has(r"^--$"):
            doc.mark("context_lines")
        if doc.exit_code not in (0, 1) and (doc.stderr_text or "").strip():
            body = doc.raw_text or ""
            if body.strip():
                return _cap(doc.replace(
                    body.rstrip("\n") + "\n" + doc.stderr_text))
            return _cap(doc.replace(doc.stderr_text), full_key="stderr_path")
        grouped = doc.search_groups_unambiguous()
        doc = doc.truncate_lines(300)
        if grouped:
            doc = doc.group_by_lines(r"^([^:]+):")
        else:
            doc.mark("search_group_ambiguous")
        return _cap(doc)

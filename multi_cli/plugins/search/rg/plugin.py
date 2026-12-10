"""rg — та же логика, что grep; ранжирование — за multi-search."""
from multi_cli.plugins import Plugin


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
    hint = "narrow: -w, --type, -g '!*test*'; дерево с реранком: multi-search PATTERN"

    def transform(self, doc):
        grouped = doc.search_groups_unambiguous()
        doc = doc.truncate_lines(300)
        if grouped:
            doc = doc.group_by_lines(r"^([^:]+):")
        else:
            doc.mark("search_group_ambiguous")
        return doc

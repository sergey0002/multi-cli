"""grep — counts-first: группы по файлам + счётчики."""
from multi_cli.plugins import Plugin


class SearchGrep(Plugin):
    name = "search/grep"
    on_empty = 'ok'
    streams = "both"
    caption = "grep matches grouped by file"
    argv_prefix = ("grep",)
    always_view = True
    preview_min_lines = 120
    preview_head = 100
    preview_tail = 30
    hint = "narrow: -w <term>, --include; только файлы: grep -l; context: -C N"

    def transform(self, doc):
        grouped = doc.search_groups_unambiguous()
        doc = doc.truncate_lines(300)
        if grouped:
            doc = doc.group_by_lines(r"^([^:]+):")
        else:
            doc.mark("search_group_ambiguous")
        return doc

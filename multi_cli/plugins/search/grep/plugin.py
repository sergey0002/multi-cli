"""grep — counts-first: группы по файлам + счётчики, cap + omitted."""
from multi_cli.plugins import Plugin

_CAP = 130
_TAIL = 30


def _cap(doc, full_key="stdout_path"):
    lines = doc.lines
    if len(lines) <= _CAP:
        return doc
    omitted = len(lines) - _CAP
    full = doc.settings.get(full_key) or ""
    marker = f"… [{omitted} lines omitted"
    return doc.replace("\n".join(
        lines[:_CAP - _TAIL] + [marker + (f" · full: {full}]" if full else "]")]
        + lines[-_TAIL:]) + "\n")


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
    hint = "narrow: -w <term>, --include; files only: grep -l; context: -C N"

    def transform(self, doc):
        if doc.has(r"^--$"):                     # контекст -A/-B/-C сохраняется
            doc.mark("context_lines")
        if doc.exit_code not in (0, 1) and (doc.stderr_text or "").strip():
            body = doc.raw_text or ""
            if body.strip():
                # Смешанный вывод: матчи stdout сохраняем, stderr — следом.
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

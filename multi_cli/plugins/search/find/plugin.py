"""find — пути + счётчики, cap 200; permission denied — verdict partial."""
from multi_cli.plugins import Plugin

_CAP = 150
_TAIL = 50


class SearchFind(Plugin):
    name = "search/find"
    on_empty = 'ok'
    streams = "both"
    caption = "find results preview"
    argv_prefix = ("find",)
    always_view = True
    preview_min_lines = 150
    preview_head = 120
    preview_tail = 30
    hint = "by content: rg <pat> <dir>; directories only: find D -type d"

    def transform(self, doc):
        argv = list(doc.argv or ())
        # Пути — только stdout: stderr при streams="both" в doc.text не считаем.
        lines = [ln.strip() for ln in (doc.raw_text or "").splitlines() if ln.strip()]
        errors = [ln.strip() for ln in (doc.stderr_text or "").splitlines()
                  if "permission denied" in ln.lower()]
        counts: dict[str, int] = {"total": len(lines)}
        kind = None
        for position, token in enumerate(argv):
            if token == "-type" and position + 1 < len(argv):
                kind = argv[position + 1]
        if kind == "d":
            counts["dirs"] = len(lines)
        elif kind == "f":
            counts["files"] = len(lines)
        items = lines[:]
        if len(lines) > _CAP:
            head_n = _CAP - _TAIL
            items = (lines[:head_n]
                     + [f"… [{len(lines) - _CAP} lines omitted]"]
                     + lines[-_TAIL:])
        preview = (errors[:10] + items) if errors else items
        doc.replace("\n".join([self.render_counts(counts)] + preview))
        if errors:
            # Ошибка доступа — не пустой список: partial + строки stderr.
            doc.answer("partial", counts,
                       errors[:10] + items,
                       doc.where("stderr") or None)
        else:
            where = doc.where("stdout") if len(lines) > _CAP else None
            doc.answer("ok", counts, items, where or None)
        return doc

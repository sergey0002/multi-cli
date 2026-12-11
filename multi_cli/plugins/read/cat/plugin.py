"""cat — окно 100+20 с omitted-маркером; binary не режется по строкам."""
from multi_cli.plugins import Plugin


def _is_binary(doc) -> bool:
    return "\x00" in (doc.raw_text or "")


class ReadCat(Plugin):
    name = "read/cat"
    on_empty = 'ok'
    caption = "file content window"
    argv_prefix = ("cat",)
    preview_min_lines = 100
    preview_head = 100
    preview_tail = 20
    hint = "full window: --read FILE +1 100; next window: --read FILE +101 100"

    def transform(self, doc):
        if doc.is_json or _is_binary(doc):
            return doc
        if doc.exit_code != 0:            # missing: stderr + hint --read
            return doc
        return doc.truncate_lines(300)

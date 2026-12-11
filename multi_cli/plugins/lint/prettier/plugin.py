"""prettier --check → только список файлов."""
from multi_cli.plugins import Plugin


class Prettier(Plugin):
    name = "lint/prettier"
    on_empty = 'ok'
    handles_failure = True
    answers = "verdict_failures"
    caption = "prettier formatting check"
    argv_prefix = ("prettier",)
    streams = "both"
    always_view = True
    hint = "format: prettier --write ."
    hint_ok = "status: ok; answer: view; format check: clean"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if not any(a == "--check" or a == "-l" or a == "--list-different"
                   or a.startswith("--check=") or a.startswith("--list-different")
                   for a in argv):
            # Форматирование/--write: stdout — содержимое, не находки.
            doc.provenance["content_delivery"] = True
            doc.answer_counts = {"lines": len(
                [ln for ln in (doc.raw_text or "").splitlines() if ln.strip()])}
            return doc
        return doc.remove_lines(r"^Checking formatting", r"^\s*$").truncate_lines(300)

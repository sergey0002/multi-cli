"""diff — hunks/line counts; содержимое остаётся в digest (план 26 T12)."""
import re

from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import error_lines

_HUNK = re.compile(r"^(\d+)(?:,(\d+))?([acd])(\d+)(?:,(\d+))?")


class SysDiff(Plugin):
    name = "sys/diff"
    argv_prefix = ("diff",)
    answers = "inventory"
    streams = "both"
    handles_failure = False          # exit 1 — есть различия, не ошибка
    on_empty = "warn"
    caption = "diff hunk and line counts"
    hint = "полный diff: stdout.path; без контекста: diff -U0"
    hint_ok = "diff summarized; changes preserved"

    def transform(self, doc):
        text = doc.text or ""
        hunks = added = deleted = 0
        for line in text.splitlines():
            if _HUNK.match(line):
                hunks += 1
            elif line.startswith(">"):
                added += 1
            elif line.startswith("<"):
                deleted += 1
        counts = {"hunks": hunks, "added": added, "deleted": deleted}
        digest = doc.truncate_lines(300)
        doc.replace(f"hunks={hunks} added={added} deleted={deleted}\n"
                    + (digest.text or ""))
        if doc.exit_code == 2:
            errors = (error_lines(doc.stderr_text or "")
                      or error_lines(text)
                      or [f"diff failed with exit code {doc.exit_code}"])
            doc.answer("failed", counts, errors[:10])
            return doc
        if hunks or added or deleted:
            # Содержимое diff — сам результат (6.37): digest остаётся.
            doc.provenance["content_delivery"] = True
            return doc
        doc.answer("empty", counts,
                   [f"hunk={hunks} added={added} deleted={deleted}"])
        return doc

"""diff — hunks/line counts; содержимое остаётся в digest (план 26 T12)."""
import re

from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import error_lines

_HUNK = re.compile(r"^(\d+)(?:,(\d+))?([acd])(\d+)(?:,(\d+))?")


class SysDiff(Plugin):
    name = "sys/diff"
    argv_prefix = ("diff",)
    always_view = True
    answers = "inventory"
    streams = "both"
    handles_failure = False          # exit 1 — есть различия, не ошибка
    on_empty = "warn"
    caption = "diff hunk and line counts"
    hint = "full diff: stdout.path; no context: diff -U0"
    hint_ok = "status: ok; answer: view; changes preserved"

    def transform(self, doc):
        text = doc.text or ""
        hunks = added = deleted = 0
        for line in text.splitlines():
            if _HUNK.match(line) or line.startswith("@@ "):
                hunks += 1
            elif line.startswith(">") or (line.startswith("+")
                                          and not line.startswith("+++")):
                added += 1
            elif line.startswith("<") or (line.startswith("-")
                                          and not line.startswith("---")):
                deleted += 1
        counts = {"hunks": hunks, "added": added, "deleted": deleted}
        digest = doc.truncate_lines(300)
        doc.replace(f"hunks={hunks} added={added} deleted={deleted}\n"
                    + (digest.text or ""))
        if doc.exit_code == 2 or (doc.exit_code != 0 and not (hunks or added or deleted)
                                  and not (doc.raw_text or "").strip()):
            errors = (error_lines(doc.stderr_text or "")
                      or error_lines(text)
                      or [f"diff failed with exit code {doc.exit_code}"])
            doc.answer("failed", counts, errors[:10])
            return doc
        if hunks or added or deleted or (doc.raw_text or "").strip():
            # Содержимое diff — сам результат (6.37): digest остаётся.
            doc.answer_counts = counts
            doc.provenance["content_delivery"] = True
            return doc
        doc.answer("empty", counts,
                   [f"hunk={hunks} added={added} deleted={deleted}"])
        return doc

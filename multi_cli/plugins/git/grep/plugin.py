"""git grep — группы по файлам, без answer (D4; план 26 T06)."""
from multi_cli.plugins import Plugin


class GitGrep(Plugin):
    name = "git/grep"
    argv_prefix = ("git", "grep")
    answers = None
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "git grep matches grouped by file"
    hint = "полный список: stdout.path; счётчик: git grep -c"
    hint_ok = "matches grouped by file; nothing else to read"

    def transform(self, doc):
        # Ошибка (exit 2) — digest из stderr, читаемость важнее группировки.
        if doc.exit_code not in (0, 1) and (doc.stderr_text or "").strip():
            return doc.replace("\n".join(doc.stderr_text.splitlines()[-40:]) + "\n")
        if not (doc.text or "").strip():
            return doc
        return doc.group_by_lines(r"^([^:]+):").truncate_lines(300)

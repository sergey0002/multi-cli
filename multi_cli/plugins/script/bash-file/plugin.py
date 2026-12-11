"""bash <script>.sh — digest окна + verdict/ошибки (план 26 T02)."""
from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import script_digest


class ScriptBashFile(Plugin):
    name = "script/bash-file"
    argv_prefix = ("bash", "*")
    exclude_argv = ("-c",)
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "bash script output summary"
    hint = "полный вывод: stdout.path; stderr: stderr.path"
    hint_ok = "script finished; output summarized"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if (len(argv) < 2 or argv[1].startswith("-")
                or not argv[1].endswith((".sh", ".bash"))):
            return doc.refuse("not a script file")
        return doc.replace(script_digest(doc))

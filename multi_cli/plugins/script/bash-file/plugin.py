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
    hint = "full output: stdout.path; stderr: stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        argv = list(doc.argv or ())
        candidate = next((tok for tok in argv[1:] if not tok.startswith("-")), "")
        if not candidate.endswith((".sh", ".bash")):
            return doc.refuse("not a script file")
        return doc.replace(script_digest(doc))

"""php <script>.php — generic digest + verdict/ошибки (план 26 T04)."""
from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import script_digest


class PhpScript(Plugin):
    name = "php"
    argv_prefix = ("php",)
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "php script output summary"
    hint = "full output: stdout.path; stderr: stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        argv = list(doc.argv or ())
        candidate = next((tok for tok in argv[1:] if not tok.startswith("-")), "")
        if not candidate or not (".php" in candidate or "/" in candidate):
            return doc.refuse("not a script file")
        return doc.replace(script_digest(doc))

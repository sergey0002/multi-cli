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
    hint = "полный вывод: stdout.path; stderr: stderr.path"
    hint_ok = "script finished; output summarized"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if (len(argv) < 2 or argv[1].startswith("-")
                or not (".php" in argv[1] or "/" in argv[1])):
            return doc.refuse("not a script file")
        return doc.replace(script_digest(doc))

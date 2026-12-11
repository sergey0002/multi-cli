"""python3 <script>.py — digest окна + verdict/ошибки (план 26 T01)."""
import re

from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import error_lines


class ScriptPythonFile(Plugin):
    name = "script/python-file"
    argv_prefix = ("python3", "*")
    exclude_argv = ("-c", "-m")
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "python script output summary"
    hint = "full output: stdout.path; traceback: stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        argv = list(doc.argv or ())
        candidate = next((tok for tok in argv[1:] if not tok.startswith("-")), "")
        if not candidate.endswith(".py"):
            return doc.refuse("not a script file")
        text = doc.text or ""
        lines = [ln for ln in text.splitlines() if ln.strip()]
        errors = error_lines(text)
        digest = doc.head_tail(100, 20)
        return digest.replace(
            f"lines: {len(lines)} errors: {len(errors)}\n" + (digest.text or ""))

"""pwsh -File <script>.ps1 — digest + verdict/ошибки (план 26 T03)."""
from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import script_digest


class ScriptPwshFile(Plugin):
    name = "script/pwsh-file"
    argv_prefix = ("pwsh", "*")
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "powershell script output summary"
    attributes = {"action": "Action", "task": "TaskNumber",
                  "branch": "ReleaseBranch"}
    hint = "full output: stdout.path; stderr: stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        if not any(tok.lower() == "-file" for tok in (doc.argv or ())):
            return doc.refuse("not a script file")
        return doc.replace(script_digest(doc))

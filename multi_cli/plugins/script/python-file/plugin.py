"""python3 <script>.py — digest окна + verdict/ошибки (план 26 T01)."""
import re

from multi_cli.plugins import Plugin

_ERROR = re.compile(r"(?i)\b(error|fatal|panic|exception|traceback)\b")


def _error_lines(text: str) -> list[str]:
    out: list[str] = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped and _ERROR.search(stripped) and stripped not in out:
            out.append(stripped)
            if len(out) >= 20:
                break
    return out


class ScriptPythonFile(Plugin):
    name = "script/python-file"
    argv_prefix = ("python3", "*")
    exclude_argv = ("-c", "-m")
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "python script output summary"
    hint = "полный вывод: stdout.path; traceback: stderr.path"
    hint_ok = "script finished; output summarized"

    def transform(self, doc):
        argv = list(doc.argv or ())
        if (len(argv) < 2 or argv[1].startswith("-")
                or not argv[1].endswith(".py")):
            return doc.refuse("not a script file")
        text = doc.text or ""
        lines = [ln for ln in text.splitlines() if ln.strip()]
        errors = _error_lines(text)
        digest = doc.head_tail(100, 20)
        return digest.replace(
            f"lines: {len(lines)} errors: {len(errors)}\n" + (digest.text or ""))

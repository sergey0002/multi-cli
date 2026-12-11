"""pip install — только «Successfully installed …»."""
from multi_cli.plugins import Plugin


class PipInstall(Plugin):
    name = "pkg/pip-install"
    on_empty = 'ok'
    answers = "verdict_failures"
    caption = "pip install digest"
    argv_prefix = ("pip", "install")
    always_view = True
    hint = "version: pip show <pkg>; lock: pip freeze"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$", r"^Requirement already satisfied").truncate_lines(300)

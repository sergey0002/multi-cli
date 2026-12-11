"""pip3 install — тот же digest, другой префикс."""
from multi_cli.plugins import Plugin


class Pip3Install(Plugin):
    name = "pkg/pip3-install"
    on_empty = 'ok'
    answers = "verdict_failures"
    caption = "pip3 install digest"
    argv_prefix = ("pip3", "install")
    always_view = True
    hint = "version: pip show <pkg>; lock: pip freeze"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$", r"^Requirement already satisfied").truncate_lines(300)

"""kubectl — компактный вывод без пустых строк."""
from multi_cli.plugins import Plugin


class Kubectl(Plugin):
    name = "docker/kubectl"
    argv_prefix = ("kubectl",)
    always_view = True
    hint = "события: kubectl get events; описания: kubectl describe <res>"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$").truncate_lines(240)

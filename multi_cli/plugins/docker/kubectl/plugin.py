"""kubectl — компактный вывод без пустых строк."""
from multi_cli.plugins import Plugin


class Kubectl(Plugin):
    name = "docker/kubectl"
    on_empty = 'warn'
    streams = "both"
    answers = "inventory"
    caption = "kubectl output digest"
    argv_prefix = ("kubectl",)
    always_view = True
    hint = "events: kubectl get events; descriptions: kubectl describe <res>"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$").truncate_lines(240)

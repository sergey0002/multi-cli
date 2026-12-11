"""docker logs — строки лога без пустых."""
from multi_cli.plugins import Plugin


class DockerLogs(Plugin):
    name = "docker/logs"
    on_empty = 'ok'
    answers = "inventory"
    caption = "docker logs tail"
    argv_prefix = ("docker", "logs")
    always_view = True
    hint = "follow flag: -f; lines: --since 10m"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$").truncate_lines(300)

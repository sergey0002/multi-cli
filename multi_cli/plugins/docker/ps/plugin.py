"""docker ps — список контейнеров без пустых строк."""
from multi_cli.plugins import Plugin


class DockerPs(Plugin):
    name = "docker/ps"
    on_empty = 'ok'
    answers = "inventory"
    caption = "docker ps list"
    argv_prefix = ("docker", "ps")
    always_view = True
    hint = "все: docker ps -a; логи: docker logs <id>"

    def transform(self, doc):
        return doc.remove_lines(r"^\s*$").truncate_lines(240)

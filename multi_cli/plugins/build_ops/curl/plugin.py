"""curl — дефолт -sS, полный вывод остаётся в spill."""
from multi_cli.plugins import Plugin


class Curl(Plugin):
    name = "build/curl"
    argv_prefix = ("curl",)
    defaults = {"args": ["-sS"],
                "skip_if_present": ["-s", "-sS", "--silent", "--verbose", "-v"]}
    hint = "HTTP-статус: curl -w '%{http_code}'; полный вывод: stdout.path"

    def transform(self, doc):
        return doc

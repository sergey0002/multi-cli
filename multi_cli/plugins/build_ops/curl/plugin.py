"""curl — дефолт -sS, полный вывод остаётся в spill."""
from multi_cli.plugins import Plugin


class Curl(Plugin):
    name = "build/curl"
    on_empty = 'warn'
    answers = "http_result"
    caption = "curl response digest"
    argv_prefix = ("curl",)
    defaults = {"args": ["-sS"],
                "skip_if_present": ["-s", "-sS", "--silent", "--verbose", "-v"]}
    hint = "HTTP-статус: curl -w '%{http_code}'; полный вывод: stdout.path"
    hint_ok = "request completed — do NOT read stdout; use -w '%{http_code}' for status."

    def transform(self, doc):
        return doc

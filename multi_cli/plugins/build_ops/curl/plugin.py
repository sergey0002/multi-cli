"""curl — дефолт -sS, полный вывод остаётся в spill."""
from multi_cli.plugins import Plugin


class Curl(Plugin):
    name = "build/curl"
    on_empty = 'warn'
    answers = "http_result"
    caption = "curl response digest"
    argv_prefix = ("curl",)
    defaults = {"args": ["-sS", "-w", "\\n__MC_HTTP__:%{http_code}"],
                "skip_if_present": ["-s", "-sS", "--silent", "--verbose", "-v",
                                     "-w", "--write-out"]}
    hint = "http status: curl -w '%{http_code}'; full output: stdout.path"
    hint_ok = "status: ok; answer: view; http_code: curl -w '%{http_code}'"

    def transform(self, doc):
        return doc

"""docker build — только результат и ошибки сборки."""
from multi_cli.plugins import Plugin


class DockerBuild(Plugin):
    name = "build/docker-build"
    on_empty = 'warn'
    handles_failure = True
    streams = "both"
    answers = "verdict_failures"
    caption = "docker build result"
    argv_prefix = ("docker", "build")
    always_view = True
    hint = "build output: stdout.path / stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        return doc.keep_lines(r"^Successfully ", r"^ERROR", r"^error",
                              r"^#.*(DONE|ERROR)").truncate_lines(300)

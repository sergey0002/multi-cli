"""npm i — синоним npm install (тот же digest)."""
from multi_cli.plugins import Plugin


class NpmI(Plugin):
    name = "build/npm-i"
    on_empty = 'ok'
    streams = "both"
    answers = "verdict_failures"
    caption = "npm install digest"
    argv_prefix = ("npm", "i")
    always_view = True
    noise_lines = []
    defaults = {"args": ["--no-audit", "--no-fund", "--loglevel=error"],
                "skip_if_present": ["--no-audit", "--audit", "--no-fund",
                                    "--fund", "--loglevel"]}
    hint = "полный вывод: stdout.path; зависимости: npm ls"
    hint_ok = "install completed — do NOT read stdout; dependencies: npm ls."

    def transform(self, doc):
        return doc.remove_lines(r"^npm WARN", r"^\s*$").truncate_lines(300)

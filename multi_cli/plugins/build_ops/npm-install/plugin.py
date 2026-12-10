"""npm install — без WARN и пустых строк, дефолтные флаги."""
from multi_cli.plugins import Plugin


class NpmInstall(Plugin):
    name = "build/npm-install"
    argv_prefix = ("npm", "install")
    always_view = True
    noise_lines = []
    defaults = {"args": ["--no-audit", "--no-fund", "--loglevel=error"],
                "skip_if_present": ["--no-audit", "--audit", "--no-fund",
                                    "--fund", "--loglevel"]}
    hint = "полный вывод: stdout.path; зависимости: npm ls"

    def transform(self, doc):
        return doc.remove_lines(r"^npm WARN", r"^\s*$").truncate_lines(300)

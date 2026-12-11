"""npm ls — дерево пакетов без псевдографики."""
from multi_cli.plugins import Plugin


class NpmLs(Plugin):
    name = "pkg/npm-ls"
    on_empty = 'warn'
    answers = "inventory"
    caption = "npm ls tree digest"
    argv_prefix = ("npm", "ls")
    always_view = True
    hint = "single package: npm ls <name>; depth: npm ls --depth=0"

    def transform(self, doc):
        return (doc.remove_lines(r"^\s*$")
                   .replace_lines((r"[├└]─+ ", ""), (r"^[│ ]+", ""))
                   .truncate_lines(240))

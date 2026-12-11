"""gh api — JSON остаётся компактным (json_compact), хинт на поля."""
from multi_cli.plugins import Plugin


class GhApi(Plugin):
    name = "gh/api"
    on_empty = 'warn'
    caption = "gh api JSON digest"
    argv_prefix = ("gh", "api")
    hint = "fields: gh api repos/x --jq .name; listing: gh api --paginate"

    def transform(self, doc):
        return doc

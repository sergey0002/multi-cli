"""cargo clippy — тот же digest, другой префикс."""
from multi_cli.plugins.lint.ruff.plugin import Ruff


class Clippy(Ruff):
    name = "lint/clippy"
    argv_prefix = ("cargo", "clippy")
    hint = "фикс: cargo clippy --fix; все цели: cargo clippy -- -D warnings"
    hint_ok = "clippy clean — do NOT read stdout/view."

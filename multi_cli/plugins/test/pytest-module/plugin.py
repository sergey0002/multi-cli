"""python -m pytest / python3 -m pytest — тот же digest, другой префикс."""
from multi_cli.plugins.test.pytest.plugin import Pytest


class PytestModule(Pytest):
    name = "test/pytest-module"
    argv_prefix = ("*", "-m", "pytest")

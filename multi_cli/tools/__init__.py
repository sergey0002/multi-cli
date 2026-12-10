"""multi_cli.tools — общий реестр операций для плагинов и CLI (план 21 A1)."""
from .base import REGISTRY, Op, apply, register, registered
from . import group, rank, scan, table, text  # noqa: F401  (регистрация операций)

__all__ = ["Op", "REGISTRY", "register", "apply", "registered"]

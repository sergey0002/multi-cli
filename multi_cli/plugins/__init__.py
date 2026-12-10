"""multi_cli.plugins — система Python-плагинов (план 20/21, C1–C3).

Публичный API:
  Plugin                        — базовый класс плагина (метаданные + transform)
  register_plugin(cls)          — регистрация в процессе
  reset_plugins()               — сброс реестра (тесты)
  load_plugins(force)           — drop-in загрузчик (env → project → user → builtin)
  pre_rewrite(cmd, cfg)         — фаза pre (дефолтные аргументы плагина)
  process(row, cfg)             — фаза post (view, метрики, errors)
  tokenize / normalize_tokens   — токенизация команды
"""
from ._dispatch import normalize_tokens, tokenize
from ._engine import pre_rewrite, process
from ._loader import load_plugins
from ._pyplugin import Plugin, register as register_plugin, reset as reset_plugins

__all__ = [
    "tokenize",
    "normalize_tokens",
    "pre_rewrite",
    "process",
    "Plugin",
    "register_plugin",
    "reset_plugins",
    "load_plugins",
]

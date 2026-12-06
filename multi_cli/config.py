"""config.py — загрузка конфигурации multi-cli.

Приоритет (выше = важнее):
  1. MULTI_CLI_CONFIG env → путь к файлу конфига
  2. ./multi-cli.json в CWD
  3. ~/.config/multi-cli/config.json
  4. встроенные дефолты
"""
import json
import os
from pathlib import Path

DEFAULT_CONFIG = {
    "tail_lines_error": 5,
    "tail_lines_ok": 0,
    "keep_days": 1,
    "truncate_line": 300,
    "timeout": 60,
    "max_output": 500000,
    "max_files_per_dir": 10,
    "parallel_workers": 8,
}

_CONFIG_CACHE: dict | None = None


def _candidate_paths() -> list[Path]:
    """Пути к файлам конфига в порядке приоритета."""
    paths: list[Path] = []
    env = os.environ.get("MULTI_CLI_CONFIG")
    if env:
        paths.append(Path(env))
    paths.append(Path.cwd() / "multi-cli.json")
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    paths.append(Path(home) / "multi-cli" / "config.json")
    return paths


def load_config(force: bool = False) -> dict:
    """Загрузить конфиг. Кешируется после первого вызова."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and not force:
        return _CONFIG_CACHE

    cfg = dict(DEFAULT_CONFIG)
    for p in _candidate_paths():
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    cfg.update(data)
                    break
            except (json.JSONDecodeError, OSError):
                continue

    for key, val in cfg.items():
        if isinstance(val, str) and key not in ():
            try:
                cfg[key] = int(val)
            except (ValueError, TypeError):
                pass

    _CONFIG_CACHE = cfg
    return cfg


def reset_cache() -> None:
    """Сбросить кеш конфига (для тестов)."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None

"""errlog.py — журнал ошибок оболочки для доработки хелперов/подсказок.

Пишет JSON-Lines в cli-results/YYYY-MM-DD/errors.log — журнал лежит в
датированном каталоге и удаляется вместе с ним по keep_days.
Фиксирует проблемы уровня обёртки: неверные атрибуты, таймауты, битые
read-спеки и т.п. — чтобы по логу улучшать hints.json и поведение.
"""
import datetime
import json
import os
from pathlib import Path

from . import store


def _log_path() -> Path:
    """Путь журнала: MULTI_CLI_ERROR_LOG env или <spill>/YYYY-MM-DD/errors.log."""
    env = os.environ.get("MULTI_CLI_ERROR_LOG")
    if env:
        return Path(env)
    return store.day_dir() / "errors.log"


def log(tool: str, kind: str, message: str, **fields) -> None:
    """Дописать запись об ошибке. Молча игнорирует невозможность записи."""
    rec = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "tool": tool,
        "kind": kind,
        "message": message,
    }
    rec.update(fields)
    try:
        p = _log_path()
        store.append_private(p, json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
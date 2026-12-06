"""errlog.py — журнал ошибок оболочки для доработки хелперов/подсказок.

Пишет JSON-Lines в cli-results/errors.log (переживает cleanup дней).
Фиксирует проблемы уровня обёртки: неверные атрибуты, таймауты, битые
read-спеки и т.п. — чтобы по логу улучшать hints.yml и поведение.
"""
import datetime
import json
import os
from pathlib import Path


def _log_path() -> Path:
    """Путь журнала: MULTI_CLI_ERROR_LOG env или cli-results/errors.log."""
    env = os.environ.get("MULTI_CLI_ERROR_LOG")
    if env:
        return Path(env)
    results = os.environ.get("MULTI_CLI_RESULTS")
    root = Path(results) if results else (Path.cwd() / "cli-results")
    root.mkdir(parents=True, exist_ok=True)
    return root / "errors.log"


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
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
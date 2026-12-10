"""hints.py — загрузка текстовых подсказок для агентов (самодокументирование).

Источники hints.json (приоритет):
  1. MULTI_CLI_HINTS env → путь к файлу
  2. ./hints.json в CWD
  3. встроенный multi_cli/hints.json

C3: YAML исключён — данные подсказок хранятся в JSON, PyYAML не требуется.
"""
import json
import os
from pathlib import Path

BUILTIN = Path(__file__).resolve().parent / "hints.json"
_CACHE: dict | None = None


def _candidate_paths() -> list[Path]:
    paths: list[Path] = []
    env = os.environ.get("MULTI_CLI_HINTS")
    if env:
        paths.append(Path(env))
    paths.append(Path.cwd() / "hints.json")
    paths.append(BUILTIN)
    return paths


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_hints(force: bool = False) -> dict:
    """Загрузить подсказки. Кешируется."""
    global _CACHE
    if _CACHE is not None and not force:
        return _CACHE
    data: dict = {}
    for p in _candidate_paths():
        if p.is_file():
            loaded = _load_json(p)
            if loaded:
                data = loaded
                break
    _CACHE = data
    return data


def reset_cache() -> None:
    """Сбросить кеш (для тестов)."""
    global _CACHE
    _CACHE = None


def _get(section: str, key: str, default: str = "") -> str:
    """Достать строку подсказки из секции."""
    data = load_hints()
    sec = data.get(section)
    if not isinstance(sec, dict):
        return default
    val = sec.get(key, default)
    return val if isinstance(val, str) else default


def format_args(section: str) -> str:
    """Собрать строку со списком атрибутов из hints[section].args."""
    data = load_hints()
    sec = data.get(section)
    if not isinstance(sec, dict):
        return ""
    args = sec.get("args")
    if not isinstance(args, dict):
        return ""
    parts = [f"{k} — {v}" for k, v in args.items()]
    return "; ".join(parts)


def hint(section: str, key: str, **kwargs) -> str:
    """Взять подсказку по ключу и подставить плейсхолдеры.

    Помимо kwargs, всегда доступен {args} = описание атрибутов секции.
    """
    tmpl = _get(section, key, "")
    if not tmpl:
        return ""
    fmt = {"args": format_args(section)}
    fmt.update(kwargs)
    try:
        return tmpl.format(**fmt)
    except (KeyError, IndexError):
        return tmpl


def error_hint(section: str, key: str, **kwargs) -> str:
    """Подсказка из hints[section].errors[key]."""
    tmpl = _get_nested(section, "errors", key)
    if not tmpl:
        return ""
    fmt = {"args": format_args(section)}
    fmt.update(kwargs)
    try:
        return tmpl.format(**fmt)
    except (KeyError, IndexError):
        return tmpl


def _get_nested(section: str, group: str, key: str, default: str = "") -> str:
    data = load_hints()
    sec = data.get(section)
    if not isinstance(sec, dict):
        return default
    grp = sec.get(group)
    if not isinstance(grp, dict):
        return default
    val = grp.get(key, default)
    return val if isinstance(val, str) else default


def info_hint(key: str, **kwargs) -> str:
    """Справочная подсказка из секции info (для успешных выводов)."""
    data = load_hints()
    sec = data.get("info")
    if not isinstance(sec, dict):
        return ""
    tmpl = sec.get(key, "")
    if not isinstance(tmpl, str) or not tmpl:
        return ""
    fmt = dict(kwargs)
    try:
        return tmpl.format(**fmt)
    except (KeyError, IndexError):
        return tmpl

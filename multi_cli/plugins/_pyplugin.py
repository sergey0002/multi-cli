"""Python-плагины: реестр, сборка OutputDoc и стадия движка (план 21 A3/A4).

Плагин — класс с атрибутами ``name`` и ``argv_prefix`` и методом
``transform(doc) -> OutputDoc``. Базовый класс ``Plugin`` появляется в C1;
до его готовности реестр принимает любой совместимый класс (утиная типизация).

Стадия вызывается из ``_engine._process_inner`` после generic/treegroup и
до YAML-операций; если плагин сработал, YAML-обработка строки пропускается.
"""
from __future__ import annotations

from typing import Any

from ._dispatch import tokenize
from ._doc import OutputDoc

PLUGINS: dict[str, type] = {}

DEFAULT_MAX_INPUT_BYTES = 1_000_000


def register(cls: type) -> type:
    """Зарегистрировать класс плагина (name + argv_prefix обязательны)."""
    name = getattr(cls, "name", None) or cls.__name__
    prefix = tuple(getattr(cls, "argv_prefix", ()) or ())
    if not prefix:
        raise ValueError(f"plugin {name}: argv_prefix is required")
    PLUGINS[name] = cls
    return cls


def reset() -> None:
    """Очистить реестр (только для тестов)."""
    PLUGINS.clear()


def match(argv: tuple[str, ...] | list[str]) -> type | None:
    """Самый специфичный плагин по префиксу argv (длиннейший префикс)."""
    best: type | None = None
    best_len = -1
    for cls in PLUGINS.values():
        prefix = tuple(getattr(cls, "argv_prefix", ()) or ())
        if not prefix or len(prefix) > len(argv):
            continue
        if tuple(argv[: len(prefix)]) != prefix:
            continue
        if len(prefix) > best_len:
            best, best_len = cls, len(prefix)
    return best


def build_doc(row: dict, text: str, orig: str, err_text: str,
              cfg: dict, pcfg: dict) -> OutputDoc:
    """Собрать OutputDoc из строки движка (без I/O)."""
    stdout_meta = row.get("stdout") or {}
    stderr_meta = row.get("stderr") or {}
    command = str(row.get("cmd", ""))
    argv = tuple(row.get("argv") or ()) or tuple(tokenize(command))
    return OutputDoc(
        command=command,
        argv=argv,
        attrs=dict(row.get("attrs") or {}),
        text=text,
        raw_text=orig,
        stderr_text=err_text,
        status=str(row.get("status", "ok")),
        exit_code=int(row.get("exit", 0) or 0),
        streams="both" if stderr_meta.get("path") else "stdout",
        budget_tokens=int(pcfg.get("budget_tokens", 0) or 0),
        settings={
            "stdout_path": stdout_meta.get("path", ""),
            "stderr_path": stderr_meta.get("path", ""),
        },
        provenance={},
        chain=[],
        depth=0,
    )


def _instantiate(cls: type, cfg: dict) -> Any:
    """Плагин принимает cfg, если его __init__ это умеет."""
    try:
        return cls(cfg)
    except TypeError:
        return cls()


def apply(doc: OutputDoc, cfg: dict, pcfg: dict,
          applied: list[str]) -> OutputDoc | None:
    """Стадия Python-плагина: матч, guard, transform, fail-open.

    Возвращает изменённый документ или ``None`` (плагин не подошёл,
    вход слишком большой или плагин упал — тогда текст остаётся прежним).
    """
    cls = match(doc.argv)
    if cls is None:
        return None

    limit = int(pcfg.get("max_input_bytes", DEFAULT_MAX_INPUT_BYTES) or 0)
    if limit and len(doc.raw_text.encode("utf-8", errors="replace")) > limit:
        applied.append("skipped_plugin_input")
        return None

    try:
        plugin = _instantiate(cls, cfg)
        out = plugin.transform(doc)
    except Exception as exc:  # fail-open: сырой вывод остаётся
        applied.append(f"plugin_error:{type(exc).__name__}")
        return None
    if not isinstance(out, OutputDoc):
        return None

    name = getattr(cls, "name", None) or cls.__name__
    out.provenance["plugin"] = name
    applied.append(f"plugin:{name}")
    return out

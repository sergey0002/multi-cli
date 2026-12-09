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

METADATA_TYPES: dict[str, tuple[type, ...]] = {
    "name": (str,),
    "argv_prefix": (tuple, list),
    "on_empty": (str, dict),
    "original": (str, dict),
    "caption": (str,),
    "answers": (str, type(None)),
    "handles_failure": (bool,),
    "streams": (str,),
    "exclude_argv": (tuple, list),
    "tests": (tuple, list),
    "children": (tuple, list),
}


class Plugin:
    """Базовый класс плагина (план 20 §2.3, план 21 C1).

    Метаданные — атрибуты класса; анализ — ``transform(doc)``; рендер и
    решение — тонкий сахар над ``tools/``. Никакого I/O и недетерминизма.
    """

    name: str = ""
    argv_prefix: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    on_empty: str | dict = "warn"          # ok|warn|error|original|message
    original: str | dict = "never"         # never|always|on_error|only
    caption: str = ""                      # ASCII English, <= 80
    answers: str | None = None             # вопрос из закрытого списка 6.18
    handles_failure: bool = False
    streams: str = "stdout"                # stdout | stderr | both
    exclude_argv: tuple[str, ...] = ()
    tests: tuple[dict, ...] = ()           # golden: input -> expected
    children: tuple[dict, ...] = ()

    def __init__(self, cfg: dict | None = None) -> None:
        self.cfg: dict = dict(cfg or {})

    # точка решения — единственный обязательный метод
    def transform(self, doc: OutputDoc) -> OutputDoc:
        raise NotImplementedError

    # --- рендер и анализ: сахар над tools/ (§2.3.1) ---
    def table(self, lines: Any, regex: str):
        """Таблица из строк по регэкспу с именованными группами."""
        from ..tools.table import Table
        return Table.parse(lines, regex)

    def critical(self, text: str) -> list[str]:
        """Строки, меняющие решение (reuse ``_critical``)."""
        from . import _critical
        return _critical.find_critical(text)

    def render_kv(self, mapping: dict) -> str:
        """``"key: value"`` по строкам, порядок словаря."""
        return "\n".join(f"{k}: {v}" for k, v in mapping.items())

    def render_counts(self, counts: dict) -> str:
        """``"passed=3 failed=0"`` — одна строка, фиксированный порядок."""
        return " ".join(f"{k}={v}" for k, v in counts.items())

    def render_section(self, title: str, lines: Any) -> str:
        """Заголовок секции + строки (детерминированно)."""
        body = "\n".join(str(ln) for ln in lines)
        return f"== {title} ==\n{body}" if body else f"== {title} =="

    def render_tree(self, tree: str) -> str:
        """ASCII-дерево уже готово — вернуть как есть."""
        return tree

    def verdict(self, doc: OutputDoc, ok: Any = (), fail: Any = ()) -> str:
        """Вердикт по маркерам: fail сильнее ok; нет маркеров — unknown."""
        if any(doc.has(p) for p in fail):
            return "failed"
        if any(doc.has(p) for p in ok):
            return "ok"
        return "unknown"

    def keep_raw(self, doc: OutputDoc) -> OutputDoc:
        """Осознанный отказ: выдать исходный вывод."""
        return doc.with_original()


def validate_plugin(cls: type) -> None:
    """Проверить метаданные класса: типы и обязательный argv_prefix."""
    name = getattr(cls, "name", None) or cls.__name__
    for attr, types in METADATA_TYPES.items():
        value = getattr(cls, attr, None)
        if value is None:
            continue  # атрибут не задан — используется значение по умолчанию
        if not isinstance(value, types):
            raise TypeError(
                f"plugin {name}: {attr} must be {'|'.join(t.__name__ for t in types)}")
    if not tuple(getattr(cls, "argv_prefix", ()) or ()):
        raise ValueError(f"plugin {name}: argv_prefix is required")
    streams = getattr(cls, "streams", "stdout")
    if streams not in ("stdout", "stderr", "both"):
        raise ValueError(f"plugin {name}: bad streams {streams!r}")


def register(cls: type) -> type:
    """Зарегистрировать класс плагина (name + argv_prefix обязательны)."""
    validate_plugin(cls)
    name = getattr(cls, "name", None) or cls.__name__
    PLUGINS[name] = cls
    return cls


def reset() -> None:
    """Очистить реестр (только для тестов)."""
    PLUGINS.clear()
    global _LOADED
    _LOADED = False


_LOADED = False


def _ensure_loaded() -> None:
    """Однократно загрузить drop-in и встроенные папки плагинов."""
    global _LOADED
    if _LOADED:
        return
    try:
        from . import _loader
        _loader.load_plugins()
    except Exception:
        pass
    _LOADED = True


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
        exclude = tuple(getattr(cls, "exclude_argv", ()) or ())
        if exclude and any(tok in exclude for tok in argv):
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
    _ensure_loaded()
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
    out.provenance["answers"] = getattr(cls, "answers", None)
    applied.append(f"plugin:{name}")
    return out

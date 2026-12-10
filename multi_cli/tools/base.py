"""tools/ — общий реестр операций (план 20 §2.5, план 21 A1).

`Op` — чистая функция ``doc -> doc`` (или над данными документа), без I/O,
детерминированная. Один реестр для плагинов и CLI: плагины вызывают операции
через методы ``OutputDoc``/``Plugin`` (сахар), CLI — напрямую.

Публичный API::

    from multi_cli.tools import Op, REGISTRY, register, apply
"""
from __future__ import annotations

from typing import Any, Callable, Protocol, runtime_checkable


@runtime_checkable
class Op(Protocol):
    """Протокол операции: вызываемый объект."""

    def __call__(self, doc: Any, *args: Any, **kwargs: Any) -> Any: ...


REGISTRY: dict[str, Callable[..., Any]] = {}


def register(op: Callable[..., Any]) -> Callable[..., Any]:
    """Зарегистрировать операцию под её именем (или ``op.__name__``).

    Повторная регистрация того же объекта идемпотентна; попытка перезаписать
    чужую операцию — ошибка (защита от случайного затирания).
    """
    name = getattr(op, "name", None) or op.__name__
    existing = REGISTRY.get(name)
    if existing is not None and existing is not op:
        raise ValueError(f"op already registered: {name}")
    REGISTRY[name] = op
    return op


def apply(name: str, doc: Any, *args: Any, **kwargs: Any) -> Any:
    """Вызвать операцию реестра по имени."""
    try:
        op = REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown op: {name}") from None
    return op(doc, *args, **kwargs)


def registered() -> list[str]:
    """Отсортированные имена операций (для отчётов и тестов)."""
    return sorted(REGISTRY)

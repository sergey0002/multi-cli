"""Table — таблица как digest (план 20 §2.4, §2.5; план 21 B1/B2).

Таблица рендерится в ASCII ``lines`` (конституция 6.11 без изменений):
фиксированная сетка, порядок колонок задан явно, сортировка детерминирована
(tie-break по всем колонкам), числа — в ASCII.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from .base import register


def _fmt(value: Any) -> str:
    """Число — без лишних нулей; остальное — как есть (ASCII-цифры)."""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def _sortable(value: Any) -> tuple[int, Any]:
    """Ключ сортировки: числа (в т.ч. строки-числа) раньше строк, стабильно."""
    if isinstance(value, bool):
        return (1, value)
    if isinstance(value, (int, float)):
        return (0, value)
    text = str(value)
    if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return (0, float(text))
    return (1, text)


@dataclass
class Table:
    """Колонки + строки-словари; все методы возвращают новую таблицу."""

    columns: list[str]
    rows: list[dict] = field(default_factory=list)

    @classmethod
    def parse(cls, lines: Iterable[str], regex: str) -> "Table":
        """Собрать таблицу из строк по регэкспу с именованными группами."""
        rx = re.compile(regex)
        names = list(rx.groupindex)
        if not names:
            raise ValueError("Table.parse: regex must have named groups")
        rows = [m.groupdict() for m in rx.finditer("\n".join(lines))]
        return cls(columns=names, rows=rows)

    def filter(self, **where: Any) -> "Table":
        """Фильтр: значение-предикат или точное равенство."""
        rows = []
        for row in self.rows:
            keep = True
            for key, expected in where.items():
                value = row.get(key)
                if callable(expected):
                    keep = bool(expected(value))
                else:
                    keep = value == expected
                if not keep:
                    break
            if keep:
                rows.append(dict(row))
        return Table(list(self.columns), rows)

    def sort(self, by: str, desc: bool = False) -> "Table":
        """Сортировка по колонке с tie-break по остальным (детерминизм)."""
        if by not in self.columns:
            raise KeyError(f"unknown column: {by}")
        others = [c for c in self.columns if c != by]

        def key(row: dict) -> tuple:
            primary = _sortable(row.get(by))
            return (primary, tuple(_sortable(row.get(c)) for c in others))

        rows = sorted(self.rows, key=key, reverse=desc)
        return Table(list(self.columns), [dict(r) for r in rows])

    def topk(self, k: int, by: str) -> "Table":
        """Первые k строк после сортировки по ``by`` (по убыванию)."""
        return self.sort(by, desc=True).limit(k)

    def limit(self, k: int) -> "Table":
        return Table(list(self.columns), [dict(r) for r in self.rows[: max(0, k)]])

    def aggregate(self, by: str, **funcs: Callable | str) -> "Table":
        """Агрегация по ключу.

        ``"count"`` — число строк в группе; callable получает список строк-словарей
        группы и возвращает значение колонки результата.
        """
        if by not in self.columns:
            raise KeyError(f"unknown column: {by}")
        groups: dict[Any, list[dict]] = {}
        for row in self.rows:
            groups.setdefault(row.get(by), []).append(row)
        columns = [by] + list(funcs)
        rows: list[dict] = []
        for key in sorted(groups, key=lambda k: _sortable(k)):
            bucket = groups[key]
            out = {by: key}
            for name, fn in funcs.items():
                if fn == "count":
                    out[name] = len(bucket)
                else:
                    out[name] = fn(bucket)
            rows.append(out)
        return Table(columns, rows)

    def to_text(self, header: bool = True) -> str:
        """ASCII-таблица с фиксированной сеткой (детерминированная)."""
        if not self.columns:
            return ""
        cells = [[_fmt(row.get(c)) for c in self.columns] for row in self.rows]
        if header:
            cells = [[_fmt(c) for c in self.columns]] + cells
        widths = [max((len(row[i]) for row in cells), default=0)
                  for i in range(len(self.columns))]
        lines = []
        for n, row in enumerate(cells):
            pad = "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row))
            lines.append(pad.rstrip())
            if header and n == 0:
                lines.append("  ".join("-" * widths[i] for i in range(len(widths))))
        return "\n".join(lines)


# --- модульные функции для реестра tools (B2) -------------------------------

def parse(lines: Sequence[str], regex: str) -> Table:
    return Table.parse(lines, regex)


def sort(table: Table, by: str, desc: bool = False) -> Table:
    return table.sort(by, desc=desc)


def topk(table: Table, k: int, by: str) -> Table:
    return table.topk(k, by)


def aggregate(table: Table, by: str, **funcs: Callable | str) -> Table:
    return table.aggregate(by, **funcs)


def to_text(table: Table, header: bool = True) -> str:
    return table.to_text(header=header)


register(parse)
register(sort)
register(topk)
register(aggregate)
register(to_text)

"""OutputDoc — документ команды для плагина (план 20 §2.2, §2.3.1, §2.3.2).

Слои контракта (SOLID):

* ``OutputDoc`` — данные команды, запросы к тексту и эмиссия результата;
* ``Plugin`` — оркестрация и рендер (``_pyplugin.py``);
* ``tools/`` — чистые функции, общие для плагинов и CLI.

Все методы детерминированы и не выполняют I/O: плагин видит только команду
(с атрибутами) и её результат (конституция 6.10).
"""
from __future__ import annotations

import re
from statistics import fmean, median
from typing import Any, Iterable, Sequence

from ..tools import scan as _scan
from ..tools import text as _text
from . import _critical, _generic, _treegroup
from .. import symbols as _symbols
from .. import tokens as _tokens
from ..rowview import relativize_text

VERDICTS = ("ok", "failed", "empty", "partial", "unknown")
_KINDS = ("digest", "original", "digest+original", "refuse")


def estimate_tokens(text: str) -> int:
    """Число токенов через единый счётчик ``tokens.count`` (план 19 T1)."""
    return _tokens.count(text)


class OutputDoc:
    """Документ, который получает и возвращает плагин.

    Поля данных — «что увидел плагин»; методы-запросы — «как извлечь нужное»;
    методы-эмиссия — «что попадёт модели».
    """

    def __init__(
        self,
        *,
        command: str = "",
        argv: Sequence[str] | None = None,
        attrs: dict | None = None,
        text: str = "",
        raw_text: str | None = None,
        stderr_text: str = "",
        status: str = "ok",
        exit_code: int = 0,
        streams: str = "stdout",
        budget_tokens: int = 0,
        settings: dict | None = None,
        provenance: dict | None = None,
        chain: Sequence[str] | None = None,
        depth: int = 0,
        original: str | None = None,
    ) -> None:
        self.command = command
        self.argv: tuple[str, ...] = tuple(argv or ())
        self.attrs: dict = dict(attrs or {})
        self.text = text
        self.raw_text = raw_text if raw_text is not None else text
        self.stderr_text = stderr_text
        self.status = status
        self.exit_code = exit_code
        self.streams = streams
        self.budget_tokens = budget_tokens
        self.settings: dict = dict(settings or {})
        self.provenance: dict = dict(provenance or {})
        self.chain: list[str] = list(chain or ())
        self.depth = depth
        self.original = original

        # Ответ плагина (6.17–6.26) и вид вывода.
        self.verdict: str | None = None
        self.answer_counts: dict[str, int] | str | None = None
        self.items: list[str] | None = None
        self.where_refs: dict[str, str] | None = None
        self.refuse_reason: str | None = None
        self.kind: str = "digest"
        self._sync_kind()

    # --- базовые свойства -------------------------------------------------

    @property
    def lines(self) -> list[str]:
        """Строки текущего текста (без пустого хвоста)."""
        return self.text.splitlines() if self.text else []

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def bytes(self) -> int:
        return len(self.text.encode("utf-8", errors="replace"))

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()

    @property
    def is_json(self) -> bool:
        return _text.is_json(self.text)

    def attr(self, key: str, default: Any = None) -> Any:
        """Атрибут команды (из ``--attr``) или значение по умолчанию."""
        return self.attrs.get(key, default)

    # --- запросы к тексту (§2.3.1) ---------------------------------------

    @staticmethod
    def _rx(pattern: str | re.Pattern[str]) -> re.Pattern[str]:
        return pattern if isinstance(pattern, re.Pattern) else re.compile(pattern)

    def grep(self, pattern: str) -> list[str]:
        """Строки, совпадающие с регэкспом."""
        rx = self._rx(pattern)
        return [ln for ln in self.lines if rx.search(ln)]

    def keep(self, *patterns: str) -> list[str]:
        """Оставить строки, совпадающие хотя бы с одним шаблоном."""
        rxs = [self._rx(p) for p in patterns]
        return [ln for ln in self.lines if any(rx.search(ln) for rx in rxs)]

    def drop(self, *patterns: str) -> list[str]:
        """Убрать строки, совпадающие хотя бы с одним шаблоном."""
        rxs = [self._rx(p) for p in patterns]
        return [ln for ln in self.lines if not any(rx.search(ln) for rx in rxs)]

    def first(self, n: int) -> list[str]:
        return self.lines[: max(0, n)]

    def last(self, n: int) -> list[str]:
        return self.lines[-max(0, n):] if n > 0 else []

    def from_marker(self, pattern: str) -> list[str]:
        """Строки от первого совпадения до конца; нет совпадения — пусто."""
        rx = self._rx(pattern)
        for i, ln in enumerate(self.lines):
            if rx.search(ln):
                return self.lines[i:]
        return []

    def between(self, start: str, end: str | None = None) -> list[str]:
        """Секция от первого ``start`` до первого ``end`` после него."""
        rx_start = self._rx(start)
        begin = None
        for i, ln in enumerate(self.lines):
            if rx_start.search(ln):
                begin = i
                break
        if begin is None:
            return []
        if end is None:
            return self.lines[begin:]
        rx_end = self._rx(end)
        for j in range(begin + 1, len(self.lines)):
            if rx_end.search(self.lines[j]):
                return self.lines[begin:j]
        return self.lines[begin:]

    def count(self, pattern: str) -> int:
        """Число вхождений регэкспа в тексте."""
        return len(self._rx(pattern).findall(self.text))

    def counts(self, **named: str) -> dict[str, int]:
        """Именованные счётчики.

        Шаблон с группой даёт число из первой группы (``passed=r"(\\d+) passed"``),
        без группы — число совпадений.
        """
        out: dict[str, int] = {}
        for name, pattern in named.items():
            rx = self._rx(pattern)
            m = rx.search(self.text)
            if m is None:
                out[name] = 0
            elif m.groups():
                try:
                    out[name] = int(m.group(1))
                except (TypeError, ValueError):
                    out[name] = 0
            else:
                out[name] = len(rx.findall(self.text))
        return out

    def extract(self, pattern: str, group: int | str = 1,
                default: Any = None) -> Any:
        """Первое совпадение (значение группы; без групп — вся строка матча)."""
        m = self._rx(pattern).search(self.text)
        if m is None:
            return default
        try:
            return m.group(group)
        except (IndexError, re.error):
            return m.group(0) if not m.groups() else default

    def findall(self, pattern: str, group: int | str = 1) -> list[str]:
        """Все значения группы по тексту (без групп — все матчи целиком)."""
        out: list[str] = []
        for m in self._rx(pattern).finditer(self.text):
            try:
                value = m.group(group)
            except (IndexError, re.error):
                value = m.group(0) if not m.groups() else None
            if value is not None:
                out.append(value)
        return out

    def numbers(self, pattern: str) -> list[float]:
        """Числа из первой группы всех совпадений."""
        out: list[float] = []
        for value in self.findall(pattern):
            try:
                out.append(float(value))
            except (TypeError, ValueError):
                continue
        return out

    def group_by(self, key_pattern: str) -> dict[str, list[str]]:
        """Группировка строк по ключу (первая группа или вся строка)."""
        rx = self._rx(key_pattern)
        out: dict[str, list[str]] = {}
        for ln in self.lines:
            m = rx.search(ln)
            if m is None:
                continue
            key = m.group(1) if m.groups() else m.group(0)
            out.setdefault(key, []).append(ln)
        return out

    def count_by(self, key_pattern: str) -> dict[str, int]:
        """Число строк на ключ."""
        return {k: len(v) for k, v in self.group_by(key_pattern).items()}

    def top(self, k: int, key_pattern: str) -> list[tuple[str, int]]:
        """Топ-k ключей по числу строк (устойчивая сортировка)."""
        items = self.count_by(key_pattern).items()
        return sorted(items, key=lambda kv: (-kv[1], kv[0]))[: max(0, k)]

    def stats(self, values: Iterable[float | int] | None = None) -> dict:
        """count/min/max/avg/p50/p95 — в токенах, если значения — тексты."""
        data: list[float] = []
        if values is None:
            values = [estimate_tokens(ln) for ln in self.lines]
        for v in values:
            try:
                data.append(float(v))
            except (TypeError, ValueError):
                continue
        if not data:
            return {"count": 0, "min": None, "max": None, "avg": None,
                    "p50": None, "p95": None}
        ordered = sorted(data)

        def pct(p: float) -> float:
            idx = min(len(ordered) - 1, max(0, round(p / 100 * (len(ordered) - 1))))
            return ordered[idx]

        return {"count": len(data), "min": ordered[0], "max": ordered[-1],
                "avg": fmean(data), "p50": median(data), "p95": pct(95)}

    def sub(self, pattern: str, repl: str) -> str:
        """Замена по регэкспу (возвращает новый текст, не меняет документ)."""
        return self._rx(pattern).sub(repl, self.text)

    def cut_lines(self, limit: int, marker: str = "…[cut]") -> str:
        """Усечение каждой строки до ``limit`` символов с маркером."""
        return "\n".join(
            ln if len(ln) <= limit else ln[:limit] + marker
            for ln in self.lines
        )

    def fit(self, text: str | None = None, budget: int | None = None) -> str:
        """Усечение текста по токенам с явным маркером (6.32)."""
        body = self.text if text is None else text
        limit = self.budget_tokens if budget is None else budget
        tokens = estimate_tokens(body)
        if limit <= 0 or tokens <= limit:
            return body
        omitted = tokens - limit
        keep_chars = max(0, limit * 4)
        return body[:keep_chars].rstrip() + f" … [{omitted} tokens omitted]"

    def preview(self, head: int = 5, tail: int = 5) -> str:
        """Head+tail предпросмотр с явным многоточием."""
        lines = self.lines
        if len(lines) <= head + tail:
            return self.text
        return "\n".join(lines[:head] + ["…"] + (lines[-tail:] if tail else []))

    # --- переиспользование кода движка (§2.3.2) ---------------------------

    def dedup(self, marker: str = "×") -> list[str]:
        """Сжатие повторов: первая встреча + ``×N`` (как ``line_ops.dedup``)."""
        seen: dict[str, int] = {}
        order: list[str] = []
        for ln in self.lines:
            if ln not in seen:
                seen[ln] = 0
                order.append(ln)
            seen[ln] += 1
        return [f"{ln} {marker}{seen[ln]}" if seen[ln] > 1 else ln
                for ln in order]

    def critical(self) -> list[str]:
        """Строки, меняющие решение (reuse ``_scan.find_critical``)."""
        return _scan.find_critical(self.text)

    def missing_critical(self, view: str | None = None) -> list[str]:
        """Критические строки оригинала, потерянные digest'ом (6.25)."""
        return _scan.missing_critical(
            self.text if view is None else view, self.raw_text)

    def json_compact(self) -> str:
        """JSON → компактные строки без потери полей (reuse ``_generic``)."""
        return _text.json_compact(self.text)

    def noise(self, *patterns: str) -> str:
        """Убрать строки-шум по шаблонам (reuse ``_text.noise_filter``)."""
        return _text.noise_filter(self.text, list(patterns))

    def strip_ansi(self, text: str | None = None) -> str:
        """Убрать ANSI-последовательности (reuse ``_text.ansi_strip``)."""
        return _text.ansi_strip(self.text if text is None else text)

    def relativize(self) -> str:
        """Сократить абсолютные пути (reuse ``rowview.relativize_text``)."""
        return relativize_text(self.text)

    def symbols(self) -> list[dict]:
        """Символы кода в тексте (reuse ``symbols.scan_text``)."""
        rows, _meta = _symbols.scan_text("<doc>", self.text)
        return rows

    def rank(self, query: str, k: int = 10) -> list[tuple[str, int]]:
        """Топ-k строк по числу терминов запроса (B5 заменит на BM25)."""
        terms = [t.lower() for t in re.split(r"\s+", query.strip()) if t]
        if not terms:
            return []
        scored = []
        for ln in self.lines:
            low = ln.lower()
            score = sum(low.count(t) for t in terms)
            if score:
                scored.append((ln, score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[: max(0, k)]

    # --- дерево (§2.3.1) ---------------------------------------------------

    def tree(self, levels: Sequence[str], mode: str = "counts",
             max_nodes: int = 20, max_lines: int = 3) -> str:
        """Иерархическое дерево со счётчиками (reuse ``_treegroup.build``)."""
        if not levels:
            raise ValueError("tree: levels required")
        from ..tools.group import build_tree
        raw = self.raw_text.encode("utf-8", errors="replace")
        text, _nodes, _used, _capped = build_tree(
            raw, list(levels), mode=mode, max_nodes=max_nodes,
            max_lines=max_lines, pointer="<doc>")
        return text

    def tree_files(self, paths: Sequence[str]) -> str:
        """Дерево путей со счётчиками (``tools.group.group_files``)."""
        from ..tools.group import group_files
        return group_files(paths)

    # --- строкные операции (универсальный API §2.3.1) ---------------------

    def _edit_lines(self, fn, *, terminator: bool = True) -> "OutputDoc":
        """Применить fn к списку строк, сохранив правило хвостового \n."""
        text = self.text
        lines = text.split("\n") if text else []
        had = text.endswith("\n")
        if had and lines and lines[-1] == "":
            lines.pop()
        lines = fn(lines)
        out = "\n".join(lines)
        if had and terminator and lines:
            out += "\n"
        return self.replace(out)

    def keep_lines(self, *patterns: str) -> "OutputDoc":
        """Оставить строки, совпадающие хотя бы с одним шаблоном."""
        pats = [self._rx(p) for p in patterns]
        return self._edit_lines(
            lambda ls: [ln for ln in ls if any(p.search(ln) for p in pats)])

    def remove_lines(self, *patterns: str) -> "OutputDoc":
        """Удалить строки, совпадающие хотя бы с одним шаблоном."""
        pats = [self._rx(p) for p in patterns]
        return self._edit_lines(
            lambda ls: [ln for ln in ls if not any(p.search(ln) for p in pats)])

    def mark(self, marker: str) -> "OutputDoc":
        """Добавить маркер в ``processing.applied`` (например, причину отказа)."""
        self.provenance.setdefault("markers", []).append(marker)
        return self

    def search_groups_unambiguous(self) -> bool:
        """Можно ли группировать ``file:line:`` по файлам (защита от_colon-шума)."""
        from ._engine import _unambiguous_search_groups
        return _unambiguous_search_groups(list(self.argv), self.text, self.command)

    def cut_from_marker(self, pattern: str) -> "OutputDoc":
        """Оставить строки от первого совпадения (с сохранением терминатора)."""
        lines = self.from_marker(pattern)
        out = "\n".join(lines)
        if self.text.endswith("\n") and lines:
            out += "\n"
        return self.replace(out)

    def strip_lines(self, *patterns: str) -> "OutputDoc":
        """Синоним ``remove_lines`` (семантика strip_lines_matching)."""
        return self.remove_lines(*patterns)

    def truncate_lines(self, limit: int) -> "OutputDoc":
        """Обрезать длинные строки с маркером; ``limit <= 0`` — не резать."""
        if limit <= 0:
            return self
        return self._edit_lines(
            lambda ls: [ln if len(ln) <= limit else ln[:limit] + " …[cut]"
                        for ln in ls])

    def replace_lines(self, *rules: tuple[str, str]) -> "OutputDoc":
        """Последовательные regex-замены в каждой строке."""
        def apply(lines: list[str]) -> list[str]:
            for pattern, repl in rules:
                rx = self._rx(pattern)
                lines = [rx.sub(repl, ln) for ln in lines]
            return lines
        return self._edit_lines(apply)

    def head_tail(self, head: int, tail: int) -> "OutputDoc":
        """Окно head+tail с маркером omits; терминатор не возвращается."""
        def cut(lines: list[str]) -> list[str]:
            if len(lines) > head + tail and (head or tail):
                return (lines[:head]
                        + [f"… [{len(lines) - head - tail} lines omitted]"]
                        + (lines[-tail:] if tail else []))
            return lines
        return self._edit_lines(cut, terminator=False)

    def dedup_lines(self) -> "OutputDoc":
        """Схлопнуть повторы с маркером ``×N``."""
        def dedup(lines: list[str]) -> list[str]:
            seen: dict[str, int] = {}
            order: list[str] = []
            for ln in lines:
                if ln not in seen:
                    seen[ln] = 0
                    order.append(ln)
                seen[ln] += 1
            return [f"{ln} ×{seen[ln]}" if seen[ln] > 1 else ln for ln in order]
        return self._edit_lines(dedup)

    def group_by_lines(self, key_pattern: str) -> "OutputDoc":
        """Секции ``<key> (N)`` + строки группы; терминатор не возвращается."""
        try:
            rx = self._rx(key_pattern)
        except re.error:      # битый шаблон — fail-open, текст не меняется
            return self

        def group(lines: list[str]) -> list[str]:
            groups: dict[tuple[bool, str], list[str]] = {}
            order: list[tuple[bool, str]] = []
            for ln in lines:
                m = rx.search(ln)
                captured = (m.group(1) if m.re.groups else m.group(0)) if m else None
                key = (captured is None, captured if captured is not None else "other")
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append(ln)
            out: list[str] = []
            for key in order:
                unmatched, label = key
                suffix = " unmatched" if unmatched else ""
                out.append(f"{label} ({len(groups[key])}{suffix})")
                out.extend(groups[key])
            return out
        return self._edit_lines(group, terminator=False)

    def extract_lines(self, pattern: str) -> "OutputDoc":
        """Оставить только совпадения (первая группа или весь матч)."""
        rx = self._rx(pattern)

        def extract(lines: list[str]) -> list[str]:
            out: list[str] = []
            for ln in lines:
                m = rx.search(ln)
                if m:
                    capture = m.group(1) if m.re.groups else m.group(0)
                    out.append(capture if capture is not None else m.group(0))
            return out
        return self._edit_lines(extract)

    def truncate_bytes(self, limit: int) -> "OutputDoc":
        """Обрезать текст до N байт (UTF-8-безопасно) с маркером."""
        encoded = self.text.encode("utf-8")
        if limit <= 0 or len(encoded) <= limit:
            return self
        cut = encoded[:limit].decode("utf-8", errors="ignore")
        return self.replace(cut + "\n…[bytes cut]")

    def aggregate_lines(self, **named: str) -> "OutputDoc":
        """Заменить текст на ``name: count`` по шаблонам."""
        def aggregate(lines: list[str]) -> list[str]:
            out: list[str] = []
            for name, pattern in named.items():
                rx = self._rx(pattern)
                out.append(f"{name}: {sum(1 for ln in lines if rx.search(ln))}")
            return out
        return self._edit_lines(aggregate, terminator=False)

    # --- решение и ответ (6.17–6.26) --------------------------------------

    def has(self, pattern: str) -> bool:
        """Есть ли совпадение в тексте (построчно: ``^``/``$`` — границы строк)."""
        rx = self._rx(pattern)
        return bool(rx.search(self.text) or re.search(pattern, self.text, re.M))

    def has_any(self, *patterns: str) -> bool:
        return any(self.has(p) for p in patterns)

    def where(self, *kinds: str) -> dict[str, str]:
        """Указатели на полные данные для поля ``where``."""
        keys = {"stdout": "stdout_path", "stderr": "stderr_path",
                "view": "view_path", "full": "full_path"}
        out: dict[str, str] = {}
        for kind in kinds:
            path = self.settings.get(keys.get(kind, kind))
            if path:
                out[kind] = path
        return out

    def answer(self, verdict: str, counts: dict[str, int] | str | None = None,
               items: list[str] | None = None,
               where: dict[str, str] | None = None) -> "OutputDoc":
        """Структурированный ответ на вопрос команды (6.17–6.26)."""
        if verdict not in VERDICTS:
            raise ValueError(f"unknown verdict: {verdict!r}")
        self.verdict = verdict
        self.answer_counts = counts
        self.items = list(items) if items is not None else None
        self.where_refs = dict(where) if where is not None else None
        self.kind = "digest"
        self.provenance["answer_only"] = True
        return self

    def refuse(self, reason: str) -> "OutputDoc":
        """Явный отказ: в контекст попадает только оригинал."""
        self.kind = "refuse"
        self.text = ""
        self.original = self.raw_text
        self.refuse_reason = reason
        return self

    # --- канонический ответ (6.19) -----------------------------------------

    def render_answer(self, max_items: int = 20, max_lines: int = 40) -> str:
        """Плоский ASCII-ответ ``view.format: answer`` (6.19–6.21).

        Ключи всегда присутствуют и идут в фиксированном порядке; усечение
        помечается ``omitted: N``.
        """
        max_lines = max(int(max_lines), 2)
        lines = [f"verdict: {self.verdict or 'unknown'}"]
        counts = self.answer_counts
        if isinstance(counts, dict):
            value = " ".join(f"{k}={v}" for k, v in counts.items()) or "none"
        elif counts:
            value = str(counts)
        else:
            value = "none"
        lines.append(f"counts: {value}")

        items = [str(it) for it in (self.items or [])]
        omitted = 0
        cleaned: list[str] = []
        for it in items:
            marker = re.search(r"\[(\d+) lines omitted\]", it)
            if marker:
                omitted += int(marker.group(1))
            else:
                cleaned.append(it)
        items = cleaned
        if len(items) > max_items:
            omitted += len(items) - max_items
            tail_keep = max_items // 4
            if tail_keep:
                items = items[: max_items - tail_keep] + items[-tail_keep:]
            else:
                items = items[:max_items]
        lines.append(f"items: {len(items) if items else 'none'}")
        lines.extend(f"item: {it}" for it in items)

        where = self.where_refs or {}
        if where:
            order = ["full", "errors", "view"] + sorted(
                k for k in where if k not in ("full", "errors", "view"))
            parts = [f"{k}={where[k]}" for k in order if k in where]
            lines.append("where: " + " ".join(parts))
        else:
            lines.append("where: none")

        if omitted:
            lines.insert(len(lines) - 1, f"omitted: {omitted}")

        def _cap_value(line: str) -> str:
            # §6.19/§6.31: значение ≤120 символов, строка ≤200; обрезка — маркером.
            # where — пути-указатели: не усекаются (искажённый путь хуже длинной строки).
            key, sep, value = line.partition(": ")
            if key == "where":
                return line
            if len(value) > 120:
                line = key + sep + value[:117] + "…[cut]"
            return line if len(line) <= 200 else line[:194] + "…[cut]"

        out = [_cap_value(ln) for ln in lines]
        if len(out) > max_lines:
            dropped = len(out) - (max_lines - 1)
            where_line = next(ln for ln in out if ln.startswith("where:"))
            out = (out[: max_lines - 2]
                   + [f"omitted: {omitted + dropped}", where_line])
        return "\n".join(out)

    # --- эмиссия (§2.2.1) ---------------------------------------------------

    def replace(self, text: str) -> "OutputDoc":
        """Заменить текст digest'а, сохранив уже установленный ``original``."""
        self.text = text
        self.provenance["answer_only"] = False
        self._sync_kind()
        return self

    def with_original(self, digest: str | None = None) -> "OutputDoc":
        """Выдать оригинал (``digest=None``) или digest + оригинал."""
        self.original = self.raw_text
        self.text = "" if digest is None else digest
        self._sync_kind()
        return self

    def clear_original(self) -> "OutputDoc":
        self.original = None
        self._sync_kind()
        return self

    def _sync_kind(self) -> None:
        if self.kind == "refuse":
            return
        if self.text and self.original:
            self.kind = "digest+original"
        elif self.original:
            self.kind = "original"
        else:
            self.kind = "digest"

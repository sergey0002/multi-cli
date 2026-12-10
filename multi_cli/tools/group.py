"""tools/group.py — деревья, группировка файлов, статистика (план 21 B3).

Один builder для движка (``_treegroup``) и плагинов (``OutputDoc.tree``):
``build_tree`` принимает уровни как строки-regex или готовые ``re.Pattern``.
Чистые функции, без I/O, детерминированный ASCII-рендер.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable, Sequence

from .. import tokens
from .base import register

TreeLevel = str | re.Pattern[str]
TreeResult = tuple[str, list[dict], set[int], bool]


def _as_pattern(level: TreeLevel) -> re.Pattern[str]:
    return level if isinstance(level, re.Pattern) else re.compile(level)


def _label(match: re.Match, pattern: re.Pattern) -> str:
    if pattern.groups:
        captured = match.group(1)
        if captured is not None:
            return captured
    return match.group(0)


def _clip(text: str, limit: int) -> str:
    """Обрезка до ``limit`` токенов (план 19); 0 — не резать."""
    if limit:
        return tokens.truncate(text, limit, " …[cut]")
    return text


def _line_spans(raw: bytes) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for index, byte in enumerate(raw):
        if byte == 0x0A:
            spans.append((start, index + 1))
            start = index + 1
    if start < len(raw):
        spans.append((start, len(raw)))
    return spans


def build_tree(raw: bytes, levels: Sequence[TreeLevel], mode: str = "counts",
               max_nodes: int = 20, max_lines: int = 3,
               pointer: str = "<doc>", truncate: int = 0,
               clean: Callable[[str], str] | None = None) -> TreeResult:
    """Построить дерево. Возвращает ``(text, nodes, levels_used, capped)``.

    Каждая строка даёт метки для всех совпавших уровней; узел уровня k
    продолжается, если его метка совпадает с текущей, иначе создаётся новый и
    более глубокие уровни сбрасываются. Строка, совпавшая только с глубокими
    уровнями, присоединяется к текущему родителю («до следующего родителя»).
    Строка без совпадений — tail текущего самого глубокого узла.
    """
    patterns = [_as_pattern(level) for level in levels]
    spans = _line_spans(raw)
    lines = [raw[start:end].decode("utf-8", errors="replace")
             for start, end in spans]
    if clean is not None:
        lines = [clean(line) for line in lines]
    lines = [line.rstrip("\r\n") for line in lines]

    nodes: list[dict] = [{
        "i": 0, "depth": 0, "label": "", "path": [], "tail": 0,
        "own_lines": [], "first": 0, "last": max(0, len(lines) - 1),
        "children": [],
    }]
    stack: dict[int, int] = {0: 0}
    used: set[int] = set()

    def touch(index: int) -> None:
        for ancestor in stack.values():
            nodes[ancestor]["last"] = index

    for index, line in enumerate(lines):
        labels: list[tuple[int, str]] = []
        for number, pattern in enumerate(patterns, start=1):
            match = pattern.search(line)
            if match:
                labels.append((number, _clip(_label(match, pattern), truncate)))
        if not labels:
            nodes[stack[max(stack)]]["tail"] += 1
            touch(index)
            continue
        for depth, label in labels:
            used.add(depth)
            current = stack.get(depth)
            if current is not None and nodes[current]["label"] == label:
                continue
            for deeper in [d for d in stack if d >= depth]:
                del stack[deeper]
            parent_depth = max(d for d in stack if d < depth)
            parent = nodes[stack[parent_depth]]
            node = {"i": len(nodes), "depth": depth, "label": label,
                    "path": parent["path"] + [label], "tail": 0,
                    "own_lines": [], "first": index, "last": index,
                    "children": []}
            parent["children"].append(node["i"])
            nodes.append(node)
            stack[depth] = node["i"]
        deepest = labels[-1][0]
        # A line without the deeper levels ends the previous deeper context.
        for deeper in [d for d in stack if d > deepest]:
            del stack[deeper]
        touch(index)
        nodes[stack[deepest]]["own_lines"].append(index)

    for node in nodes:
        node["count"] = node["last"] - node["first"] + 1

    capped = False
    out: list[str] = []

    def render(index: int, indent: int) -> None:
        nonlocal capped
        node = nodes[index]
        if index:
            out.append(f"{'  ' * (indent - 1)}{node['label']} ({node['count']})")
        elif node["tail"]:
            out.append(f"other ({node['tail']})")
        shown = node["children"][:max_nodes]
        hidden = len(node["children"]) - len(shown)
        if hidden > 0:
            capped = True
        for child in shown:
            render(child, indent + 1)
        if hidden > 0:
            out.append(f"{'  ' * indent}… +{hidden} nodes → {pointer}")
        if mode == "lines" and max_lines:
            own = [lines[position] for position in node["own_lines"]]
            out.extend(f"{'  ' * indent}{_clip(item, truncate)}"
                       for item in own[:max_lines])

    render(0, 0)
    if not out:
        raise ValueError("empty tree")
    return "\n".join(out) + "\n", nodes, used, capped


def group_files(paths: Iterable[str]) -> str:
    """Дерево путей со счётчиками (детерминированный ASCII-рендер)."""
    root: dict = {}
    for path in paths:
        parts = [p for p in str(path).replace("\\", "/").split("/") if p]
        if not parts:
            continue
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
        leaf = parts[-1]
        node[leaf] = node.get(leaf, 0) + 1 if isinstance(node.get(leaf), int) else 1

    lines: list[str] = []

    def _count_files(node: dict) -> int:
        total = 0
        for key, value in node.items():
            if key.endswith("/"):
                total += _count_files(value)
            else:
                total += value
        return total

    def walk(node: dict, prefix: str) -> None:
        dirs = sorted(k for k in node if k.endswith("/"))
        files = sorted(k for k in node if not k.endswith("/"))
        for d in dirs:
            lines.append(f"{prefix}{d} ({_count_files(node[d])})")
            walk(node[d], prefix + "  ")
        for f in files:
            n = node[f]
            lines.append(f"{prefix}{f}" + (f" ×{n}" if n > 1 else ""))

    walk(root, "")
    return "\n".join(lines) + ("\n" if lines else "")


def stats(text: str) -> dict:
    """Статистика текста: строки, байты, символы, оценка в токенах."""
    return {
        "lines": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
        "bytes": len(text.encode("utf-8", errors="replace")),
        "chars": len(text),
        "tokens": len(text) // 4,
    }


register(build_tree)
register(group_files)
register(stats)

__all__ = ["build_tree", "group_files", "stats", "TreeResult"]

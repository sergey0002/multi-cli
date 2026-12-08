"""_treegroup.py — иерархическая группировка строк в дерево со счётчиками.

Уровни — упорядоченный список regex. Один проход по строкам источника:
первое совпавшее условие выигрывает (родитель сильнее ребёнка). Строка уровня
k открывает узел; строки более глубоких уровней до следующего совпадения уровня
<= k становятся его детьми. Строки без совпадений — tail текущего узла.

Диапазоны узлов — байтовые смещения в исходном spill: декодирование движка
(`_verified_spill`) нормализует переводы строк, поэтому номера строк не
переносятся на байты CRLF/CR-источника.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

MODES = ("counts", "lines")
OPTION_KEYS = ("mode", "max_nodes", "max_lines")
SOURCE_CHANNEL = "stdout"


class TreegroupError(ValueError):
    """Некорректная спецификация уровней или опций."""


def _int_opt(value: Any, name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise TreegroupError(f"bad {name}")
    return value


def _coerce_int(value: Any) -> Any:
    """CLI attributes arrive as strings; accept digit-only numeric options."""
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return value


def _settings(pcfg: dict) -> dict:
    raw = pcfg.get("treegroup")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise TreegroupError("bad treegroup config")
    return {
        "max_levels": _int_opt(raw.get("max_levels", 4), "max_levels", 1),
        "max_nodes": _int_opt(raw.get("max_nodes", 20), "max_nodes", 1),
        "max_lines": _int_opt(raw.get("max_lines", 3), "max_lines", 0),
        "max_pattern_len": _int_opt(raw.get("max_pattern_len", 512),
                                    "max_pattern_len", 1),
    }


def _attr_levels(attrs: dict) -> tuple[list[str], dict]:
    """Отделить уровни `treegroup.<N>` от опций; порядок — по числу."""
    levels: list[tuple[int, str]] = []
    options: dict = {}
    for key, value in attrs.items():
        if not key.startswith("treegroup."):
            continue
        suffix = key[len("treegroup."):]
        if suffix.isdigit():
            levels.append((int(suffix), value))
        elif suffix in OPTION_KEYS:
            options[suffix] = value
        else:
            raise TreegroupError(f"bad attr {key}")
    levels.sort(key=lambda item: item[0])
    return [pattern for _, pattern in levels], options


def resolve(manifest: dict | None, attrs: dict, pcfg: dict) -> tuple[dict | None, str]:
    """Собрать спецификацию из манифеста и ad-hoc атрибутов.

    Возвращает `(spec, reason)`: `spec=None` и причина отказа, либо
    `reason="ok"`. `not_requested` означает, что уровни не заданы вовсе.
    """
    try:
        limits = _settings(pcfg)
    except TreegroupError:
        return None, "bad_config"

    declared = (manifest or {}).get("treegroup")
    if declared is None:
        declared = {}
    if not isinstance(declared, dict):
        return None, "bad_manifest"
    try:
        attr_levels, attr_options = _attr_levels(attrs)
    except TreegroupError:
        return None, "bad_attr"

    levels = attr_levels or declared.get("levels") or []
    if not isinstance(levels, list) or not levels:
        if attr_options or declared:
            return None, "bad_levels"
        return None, "not_requested"
    if len(levels) > limits["max_levels"]:
        return None, "too_many_levels"

    compiled: list[re.Pattern] = []
    for pattern in levels:
        if not isinstance(pattern, str) or not pattern:
            return None, "bad_levels"
        if len(pattern) > limits["max_pattern_len"]:
            return None, "pattern_too_long"
        try:
            compiled.append(re.compile(pattern))
        except re.error:
            return None, "bad_levels"

    options = dict(declared)
    options.update(attr_options)
    mode = options.get("mode", "counts")
    if mode not in MODES:
        return None, "bad_mode"
    try:
        max_nodes = _int_opt(_coerce_int(options.get("max_nodes",
                                                     limits["max_nodes"])),
                             "max_nodes", 1)
        max_lines = _int_opt(_coerce_int(options.get("max_lines",
                                                     limits["max_lines"])),
                             "max_lines", 0)
    except TreegroupError:
        return None, "bad_options"

    return {"levels": compiled, "mode": mode, "max_nodes": max_nodes,
            "max_lines": max_lines}, "ok"


def line_spans(raw: bytes) -> list[tuple[int, int]]:
    """Байтовые диапазоны строк `[start, end)` с учётом терминатора.

    Разбиение совпадает с универсальной нормализацией переводов строк
    (`\\r\\n`, `\\r`, `\\n`), терминальный перевод не создаёт пустой строки.
    """
    spans: list[tuple[int, int]] = []
    start = 0
    index = 0
    size = len(raw)
    while index < size:
        byte = raw[index]
        if byte == 13:
            index += 2 if index + 1 < size and raw[index + 1] == 10 else 1
            spans.append((start, index))
            start = index
        elif byte == 10:
            index += 1
            spans.append((start, index))
            start = index
        else:
            index += 1
    if start < size:
        spans.append((start, size))
    return spans


def _label(match: re.Match, pattern: re.Pattern) -> str:
    if pattern.groups:
        captured = match.group(1)
        if captured is not None:
            return captured
    return match.group(0)


def _clip(text: str, limit: int) -> str:
    if limit and len(text) > limit:
        return text[:limit] + " …[cut]"
    return text


def build(raw: bytes, spec: dict, pointer: str, truncate: int = 0,
          clean: Callable[[str], str] | None = None) -> tuple[str, list[dict], set[int], bool]:
    """Построить дерево. Возвращает `(text, nodes, levels_used, capped)`.

    Каждая строка даёт метки для всех совпавших уровней; узел уровня k
    продолжается, если его метка совпадает с текущей, иначе создаётся новый и
    более глубокие уровни сбрасываются. Строка, совпавшая только с глубокими
    уровнями, присоединяется к текущему родителю («до следующего родителя»).
    Строка без совпадений — tail текущего самого глубокого узла.
    """
    spans = line_spans(raw)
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
        for number, pattern in enumerate(spec["levels"], start=1):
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
        shown = node["children"][:spec["max_nodes"]]
        hidden = len(node["children"]) - len(shown)
        if hidden > 0:
            capped = True
        for child in shown:
            render(child, indent + 1)
        if hidden > 0:
            out.append(f"{'  ' * indent}… +{hidden} nodes → {pointer}")
        if spec["mode"] == "lines" and spec["max_lines"]:
            own = [lines[position] for position in node["own_lines"]]
            out.extend(f"{'  ' * indent}{_clip(item, truncate)}"
                       for item in own[:spec["max_lines"]])

    render(0, 0)
    if not out:
        raise TreegroupError("empty tree")
    return "\n".join(out) + "\n", nodes, used, capped


def serialize(nodes: list[dict], raw: bytes, source_sha: str) -> str:
    """JSONL-индекс узлов: байтовый диапазон поддерева в исходном spill."""
    spans = line_spans(raw)
    rows: list[str] = []
    for node in nodes:
        first = spans[node["first"]][0] if spans else 0
        last = spans[node["last"]][1] if spans else 0
        rows.append(json.dumps({
            "i": node["i"], "depth": node["depth"], "path": node["path"],
            "count": node["count"], "tail": node["tail"],
            "lines": node["last"] - node["first"] + 1,
            "range": [first, last],
            "source": {"channel": SOURCE_CHANNEL, "sha256": source_sha},
        }, ensure_ascii=False))
    return "\n".join(rows) + "\n"

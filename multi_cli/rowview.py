"""rowview.py — проекция row/_meta для вывода (compact по умолчанию).

Внутренний row остаётся полным: sha256 нужен самому движку (верификация
источника, fail-open, дедуп, ref-снапшоты, --expand, treegroup-индекс) и
bench-гейтам. Проекция применяется только на emit-слое.

Путь — точечный, `*` — любой ключ, суффикс `@value` — «только при этом
значении» (например `processing.state@skipped_not_smaller`).
"""
from __future__ import annotations

import os

DEFAULT_DROP = [
    "stdout.sha256", "stderr.sha256", "read.sha256", "binary.sha256",
    "view.sha256", "view.based_on", "view.plugin", "view.format",
    "view.applied", "content_hash", "_explicit_view",
    "processing.ratio", "processing.defaults_used",
    "processing.state@skipped_not_smaller",
    "_meta.plugins.*.tokens_est", "_meta.plugins.*.tokens_saved",
]
DEFAULT_KEEP: list[str] = []


def _parse_path(path: str) -> tuple[tuple[str, ...], str | None]:
    """'a.b@x' → (('a', 'b'), 'x')."""
    cond = None
    if "@" in path:
        path, cond = path.rsplit("@", 1)
    segments = tuple(part for part in path.split(".") if part)
    return segments, cond


def validate(cfg: dict) -> str | None:
    """Вернуть текст ошибки конфигурации `row` либо None."""
    row = cfg.get("row")
    if row is None:
        return None
    if not isinstance(row, dict):
        return "row must be an object"
    compact = row.get("compact", True)
    if not isinstance(compact, bool):
        return "row.compact must be a boolean"
    for key in ("drop", "keep"):
        value = row.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            return f"row.{key} must be an array of nonempty strings"
    return None


def resolve(cfg: dict) -> dict:
    """Итоговые настройки проекции: {compact, drop, keep}."""
    row = cfg.get("row") if isinstance(cfg.get("row"), dict) else {}
    compact = row.get("compact", True)
    drop = row.get("drop", DEFAULT_DROP)
    keep = row.get("keep", DEFAULT_KEEP)
    mode = cfg.get("_row") or os.environ.get("MULTI_CLI_ROW", "")
    if mode == "full":
        compact = False
    elif mode == "compact":
        compact = True
    return {
        "compact": bool(compact),
        "drop": tuple(_parse_path(p) for p in drop if isinstance(p, str) and p),
        "keep": tuple(_parse_path(p) for p in keep if isinstance(p, str) and p),
    }


def _matches(path: tuple[str, ...], spec: tuple[tuple[str, ...], str | None]) -> bool:
    segments, _ = spec
    if len(segments) != len(path):
        return False
    return all(seg == "*" or seg == actual for seg, actual in zip(segments, path))


def _project(node, prefix: tuple[str, ...], settings: dict):
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            path = prefix + (key,)
            dropped = False
            for spec in settings["drop"]:
                if not _matches(path, spec):
                    continue
                cond = spec[1]
                if cond is None or (isinstance(value, str) and value == cond):
                    dropped = True
                    break
            if dropped and not any(_matches(path, spec) for spec in settings["keep"]):
                continue
            out[key] = _project(value, path, settings)
        return out
    if isinstance(node, list):
        return [_project(item, prefix, settings) for item in node]
    return node


def project_row(row: dict, cfg: dict) -> dict:
    """Сокращённая копия row; входной row не изменяется."""
    settings = resolve(cfg)
    if not settings["compact"]:
        return row
    return _project(row, (), settings)


def project_meta(meta: dict, cfg: dict) -> dict:
    """Сокращённая копия _meta (пути drop начинаются с `_meta.`)."""
    settings = resolve(cfg)
    if not settings["compact"]:
        return meta
    return _project(meta, ("_meta",), settings)


def compact_enabled(cfg: dict) -> bool:
    return bool(resolve(cfg)["compact"])

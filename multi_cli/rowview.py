"""rowview.py — проекция row/_meta для вывода (signal-only, compact по умолчанию).

Внутренний row остаётся полным: sha256 нужен самому движку (верификация
источника, fail-open, дедуп, ref-снапшоты, --expand, treegroup-индекс) и
bench-гейтам. Проекция применяется только на emit-слое.

Правила:
  * `drop` — точечные пути; `*` — любой ключ (в т.ч. элемент списка), суффикс
    `@value` — «только при этом значении»;
  * структурные правила (не выражаются путями) — булевы флаги `row.*`;
  * `keep` возвращает только путевые дропы.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import tokens

DEFAULT_DROP = [
    "stdout.sha256", "stderr.sha256", "read.sha256", "binary.sha256",
    "view.sha256", "view.based_on", "view.plugin", "view.format",
    "view.applied",     "content_hash", "_explicit_view",
    "original.sha256", "original.based_on", "original.chars",
    "groups.sha256", "groups.lines", "_errors_section",
    "processing.plugin", "processing.applied", "processing.ratio",
    "processing.defaults_used", "processing.caption",
    "_mc_processed", "_mc_hint_attached", "_passthrough", "_view_truncated",
    "processing.state@applied", "processing.state@skipped_not_smaller",
    "filter_expr", "attrs", "filter.expr",
    "file", "offset", "limit", "symbols.offset", "symbols.limit",
    "_meta.plugins", "_meta.schema",
]
DEFAULT_KEEP: list[str] = []

DEFAULT_ROW = {
    "compact": True,
    "schema": 3,
    "drop": DEFAULT_DROP,
    "keep": DEFAULT_KEEP,
    "omit_empty_channels": True,
    "timeout_only_when_true": True,
    "exit_only_when_nonzero": True,
    "cmd_executed_when_differs": True,
    "ms_threshold_ms": 500,
    "relative_paths": True,
    "inline_max_tokens": 50,   # ≈200 байт ASCII (план 19); inline_max_bytes — deprecated
    "inline_only_when_detail_meta": True,
    "keep_line_counts": False,
    "dup_channels_minimal": True,
    "errors_only_when_found": True,
    "row_hint_only_on_failure": False,
    "bytes_with_text": False,
    "success_hint": True,
    "meta_only_nonzero": True,
    "truncated_only_when_true": True,
    "raw_tokens_only_when_nonzero": True,
}

CHANNELS = ("stdout", "stderr", "read", "view", "binary", "original", "groups")
INLINE_CHANNELS = ("stdout", "stderr", "read")
_BOOL_KEYS = (
    "compact", "omit_empty_channels", "timeout_only_when_true",
    "exit_only_when_nonzero", "cmd_executed_when_differs",
    "relative_paths", "inline_only_when_detail_meta", "keep_line_counts",
    "dup_channels_minimal", "errors_only_when_found",
    "row_hint_only_on_failure", "bytes_with_text", "success_hint",
    "meta_only_nonzero",
    "truncated_only_when_true", "raw_tokens_only_when_nonzero",
)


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
    for key in _BOOL_KEYS:
        if key in row and not isinstance(row[key], bool):
            return f"row.{key} must be a boolean"
    for key in ("drop", "keep"):
        value = row.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            return f"row.{key} must be an array of nonempty strings"
    for key in ("inline_max_tokens", "inline_max_bytes"):
        if key not in row:
            continue
        limit = row[key]
        if type(limit) is not int or limit < 0:
            return f"row.{key} must be a nonnegative integer"
    schema = row.get("schema", DEFAULT_ROW["schema"])
    if type(schema) is not int:
        return "row.schema must be an integer"
    threshold = row.get("ms_threshold_ms", DEFAULT_ROW["ms_threshold_ms"])
    if type(threshold) is not int or threshold < 0:
        return "row.ms_threshold_ms must be a nonnegative integer"
    return None


def resolve(cfg: dict) -> dict:
    """Итоговые настройки проекции."""
    row = cfg.get("row") if isinstance(cfg.get("row"), dict) else {}
    settings = {key: row.get(key, default) for key, default in DEFAULT_ROW.items()}
    mode = cfg.get("_row") or os.environ.get("MULTI_CLI_ROW", "")
    if mode == "full":
        settings["compact"] = False
    elif mode == "compact":
        settings["compact"] = True
    settings["compact"] = bool(settings["compact"])
    # план 19: приоритет у токенового ключа; устаревший байтовый пересчитывается
    # в токены (bytes // 4) с однократным warning.
    if "inline_max_tokens" in row:
        settings["inline_max_tokens"] = max(0, int(row["inline_max_tokens"]))
    elif "inline_max_bytes" in row:
        from . import config as _config
        _config.warn_deprecated("row.inline_max_bytes", "row.inline_max_tokens")
        settings["inline_max_tokens"] = max(0, int(row["inline_max_bytes"]) // 4)
    else:
        settings["inline_max_tokens"] = DEFAULT_ROW["inline_max_tokens"]
    if cfg.get("info_messages") is True:
        # Информационные сообщения публикуются всегда, включая успешные прогоны.
        settings["success_hint"] = True
        settings["row_hint_only_on_failure"] = False
    settings["detail"] = cfg.get("_detail", "meta")
    settings["drop"] = tuple(
        _parse_path(p) for p in settings["drop"] if isinstance(p, str) and p)
    settings["keep"] = tuple(
        _parse_path(p) for p in settings["keep"] if isinstance(p, str) and p)
    return settings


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
        # Элемент списка адресуется сегментом `*`.
        return [_project(item, prefix + ("*",), settings) for item in node]
    return node


def relative_path(path):
    """Путь относительно CWD, если он внутри; иначе абсолютный."""
    if not isinstance(path, str) or not path:
        return path
    cwd = Path.cwd()
    candidate = Path(path)
    if not candidate.is_absolute() or not candidate.is_relative_to(cwd):
        return path
    return str(candidate.relative_to(cwd))


def relativize_text(text):
    """Убрать префикс CWD из абсолютных путей внутри текста (hint)."""
    if not isinstance(text, str) or not text:
        return text
    prefix = os.getcwd().rstrip(os.sep) + os.sep
    return text.replace(prefix, "") if prefix in text else text


def _inline_text(path: str, limit: int) -> str | None:
    """Текст малого канала для inline-публикации либо None.

    ``limit`` — бюджет в **токенах** (план 19): файл заведомо больше бюджета
    (размер > 16 байт/токен) не читается вовсе; иначе считается точное число
    токенов через ``tokens.count``.
    """
    try:
        size = os.stat(path).st_size
    except OSError:
        return None
    if size > max(0, int(limit)) * 16:
        return None
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return None
    if not raw or b"\x00" in raw:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if tokens.count(text) > limit:
        return None
    from .plugins import _engine
    if _engine._has_secret(text):
        return None
    return text


def _shape_row(row: dict, settings: dict) -> dict:
    out = dict(row)
    if settings["cmd_executed_when_differs"] and out.get("cmd_executed") == out.get("cmd"):
        out.pop("cmd_executed", None)
    if settings["timeout_only_when_true"] and out.get("timeout") is False:
        out.pop("timeout", None)
    if settings["exit_only_when_nonzero"] and out.get("exit") == 0 \
            and out.get("status") == "ok":
        out.pop("exit", None)
    if isinstance(out.get("ms"), int) and out["ms"] < settings["ms_threshold_ms"]:
        out.pop("ms", None)
    if settings["relative_paths"] and isinstance(out.get("hint"), str):
        out["hint"] = relativize_text(out["hint"])
    has_dup = any(isinstance(out.get(channel), dict)
                  and out[channel].get("dup_of") for channel in CHANNELS)
    if settings["row_hint_only_on_failure"] and out.get("status") == "ok" \
            and not has_dup:
        _state = (out.get("processing") or {}).get("state")
        if _state in (None, "applied", "skipped_not_smaller"):
            out.pop("hint", None)

    state = (out.get("processing") or {}).get("state")
    inline_ok = (settings["inline_max_tokens"] > 0
                 and (not settings["inline_only_when_detail_meta"]
                      or settings["detail"] == "meta")
                 and state != "skipped_protected"
                 and not out.get("source_error"))
    inlined: list[str] = []

    for channel in CHANNELS:
        meta = out.get(channel)
        if meta is None:
            if settings["omit_empty_channels"]:
                out.pop(channel, None)
            continue
        if not isinstance(meta, dict):
            continue
        if not any(k in meta for k in ("bytes", "path", "dup_of", "tail")):
            continue  # не канал-кортеж (напр. вложенный groups в тестах drop)
        if settings["omit_empty_channels"] and not meta.get("bytes") \
                and not meta.get("dup_of") and not meta.get("tail"):
            out.pop(channel, None)
            continue
        if settings["dup_channels_minimal"] and meta.get("dup_of"):
            minimal = {"dup_of": meta["dup_of"]}
            if isinstance(meta.get("lines"), list):
                minimal["lines"] = meta["lines"]
            out[channel] = minimal
            continue
        if not settings["keep_line_counts"] and isinstance(meta.get("lines"), int) \
                and not isinstance(meta.get("lines"), bool):
            meta.pop("lines", None)
        if settings["relative_paths"] and meta.get("path"):
            meta["path"] = relative_path(meta.get("path"))
        if not inline_ok or channel not in INLINE_CHANNELS:
            continue
        if not meta.get("path"):
            continue
        size = int(meta.get("bytes") or 0)
        if size <= 0:
            continue
        text = _inline_text(meta["path"], settings["inline_max_tokens"])
        if text is None:
            continue
        item = {"text": text}
        if settings["bytes_with_text"]:
            item["bytes"] = size
        out[channel] = item
        inlined.append(text)

    ptext = out.pop("_passthrough_text", None)
    out.pop("_passthrough", None)
    if isinstance(ptext, str):
        # §4.20.1: passthrough-канал — {text, bytes} (bytes исходного канала).
        meta = out.get("stdout") if isinstance(out.get("stdout"), dict) else {}
        size = int(meta.get("bytes") or len(ptext.encode("utf-8", errors="replace")))
        out["stdout"] = {"text": ptext, "bytes": size}
    view = out.get("view")
    if inline_ok and isinstance(view, dict) and view.get("path") \
            and 0 < int(view.get("bytes") or 0):
        text = _inline_text(view["path"], settings["inline_max_tokens"])
        if text is not None:
            if text in inlined:
                out.pop("view", None)
            else:
                item = {"text": text}
                if settings["bytes_with_text"]:
                    item["bytes"] = int(view["bytes"])
                out["view"] = item

    # 6.20/6.37: compact-проекция не дублирует данные. Если view содержит
    # все строки инлайн-канала, остаётся более компактная из двух форм.
    view_item = out.get("view")
    if isinstance(view_item, dict) and isinstance(view_item.get("text"), str):
        vtext = view_item["text"]
        for channel in ("stdout", "stderr"):   # read — окно, view не дублирует
            item = out.get(channel)
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            lines = [ln for ln in item["text"].splitlines() if ln.strip()]
            if not lines or not all(ln in vtext for ln in lines):
                continue
            if len(item["text"]) <= len(vtext):
                out.pop("view", None)
                break
            out.pop(channel, None)

    errors = out.get("errors")
    if isinstance(errors, dict):
        if settings["errors_only_when_found"] and not errors.get("count"):
            out.pop("errors", None)
        elif settings["relative_paths"] and "file" in errors:
            errors["file"] = relative_path(errors["file"])
    groups = out.get("groups")
    if isinstance(groups, dict) and settings["relative_paths"] and "path" in groups:
        groups["path"] = relative_path(groups["path"])
    if isinstance(out.get("processing"), dict) and not out["processing"]:
        out.pop("processing", None)
    if out.get("hint") == "":
        out.pop("hint", None)
    for key in ("stdout_text", "stderr_text", "read_text", "preview"):
        if key in out and not out[key]:
            out.pop(key, None)
    return out


ROW_ORDER = ("id", "cmd", "cmd_executed", "status", "exit", "ms",
             "stdout", "stderr", "read", "timeout", "binary", "view",
             "errors", "original", "groups", "processing", "hint")


def order_row(row: dict) -> dict:
    """§8.1: фиксированный порядок ключей row; прочие поля — в конец."""
    if not isinstance(row, dict):
        return row
    ordered = {key: row[key] for key in ROW_ORDER if key in row}
    ordered.update({key: value for key, value in row.items() if key not in ROW_ORDER})
    return ordered


def project_row(row: dict, cfg: dict) -> dict:
    """Сокращённая копия row; входной row не изменяется."""
    settings = resolve(cfg)
    if not settings["compact"]:
        return row
    return order_row(_shape_row(_project(row, (), settings), settings))


def project_meta(meta: dict, cfg: dict) -> dict:
    """Сокращённая копия _meta (пути drop начинаются с `_meta.`)."""
    settings = resolve(cfg)
    if not settings["compact"]:
        return meta
    out = _project(meta, ("_meta",), settings)
    if settings["meta_only_nonzero"]:
        if not out.get("failed"):
            out.pop("failed", None)
        if not out.get("timeout"):
            out.pop("timeout", None)
    if settings["truncated_only_when_true"] and not out.get("truncated"):
        out.pop("truncated", None)
    if settings["raw_tokens_only_when_nonzero"] and not out.get("raw_tokens"):
        out.pop("raw_tokens", None)
    if isinstance(out.get("ms"), int) and out["ms"] < settings["ms_threshold_ms"]:
        out.pop("ms", None)
    if not settings["success_hint"] and not meta.get("failed"):
        out.pop("hint", None)
    elif settings["relative_paths"] and isinstance(out.get("hint"), str):
        out["hint"] = relativize_text(out["hint"])
    return out


def compact_enabled(cfg: dict) -> bool:
    return bool(resolve(cfg)["compact"])


def schema_version(cfg: dict) -> int:
    """Версия контракта вывода (публикуется только в полном режиме)."""
    return int(resolve(cfg)["schema"])

"""config.py — загрузка конфигурации multi-cli.

Приоритет (выше = важнее):
  1. MULTI_CLI_CONFIG env → путь к файлу конфига
  2. ./multi-cli.json в CWD
  3. ~/.config/multi-cli/config.json
  4. встроенные дефолты
"""
import json
import os
from pathlib import Path

DEFAULT_CONFIG = {
    "tail_lines_error": 5,
    "tail_lines_ok": 0,
    "tail_lines_threshold": 3,   # хвост при успехе — только если строк больше порога
    "keep_days": 1,
    "truncate_line": 300,
    "timeout": 60,
    "max_output": 500000,
    "max_files_per_dir": 10,
    "parallel_workers": 8,
    # --- движок плагинов (C1) ---
    "ratio_gate": 0.9,          # не делать view, если экономим <10%
    "preview_min_lines": 200,
    "preview_head": 100,
    "preview_tail": 50,
    "stderr_floor": 0.2,        # ≥20% капа объединённого превью — stderr
    "recover_critical_lines": 20,
    "min_input_length": 0,      # 0 = выключен глобально
    "lossless": False,
    "ansi": True,
    "json_compact": True,
    "noise_lines": [
        r"^npm (WARN|notice) ",
        r"^added \d+ packages",
        r"^\s*$",
    ],
    "plugins": {},              # deep-override настроек по имени плагина
    "economics": {"tiers": {}},
    "errors": {"max_inline": 10},
    "dedup": {"enabled": True, "range_refs": True, "ttl_hours": 0.5},
    # --- raw: --raw всегда обходит rewrite и дедуп; plugins=true возвращает
    # пост-обработку (view, critical/success-строки, errors-sidecar) ---
    "raw": {"plugins": False},
    # --- pass-through одиночной короткой команды (конституция 4.20) ---
    "passthrough": {"enabled": True, "max_bytes": 1500,
                    "single_position_only": True, "keep_spill": True,
                    "ansi": True, "safe_list": True},
    # --- info_messages: всегда показывать информационные сообщения
    # (хинты обёртки при успехе + success-диагностика в sidecar) ---
    "info_messages": False,
    # --- метрики: отдельное хранение и удержание (переживает keep_days spill) ---
    "metrics": {"enabled": True, "keep_days": 30},
    "max_output_tokens": 0,   # 0 = выключен; иначе cap = tokens*4 байт
    # --- treegroup (doc/plan/18-treegroup.md): иерархическая группировка строк ---
    "treegroup": {"max_levels": 4, "max_nodes": 20, "max_lines": 3,
                  "max_pattern_len": 512},
    # --- row projection: signal-only вывод (см. rowview.py) ---
    "row": {
        "compact": True,
        "schema": 3,
        "drop": [
            "stdout.sha256", "stderr.sha256", "read.sha256", "binary.sha256",
            "view.sha256", "view.based_on", "view.plugin", "view.format",
            "view.applied", "content_hash", "_explicit_view",
            "processing.plugin", "processing.applied", "processing.ratio",
            "processing.defaults_used",
            "processing.state@applied", "processing.state@skipped_not_smaller",
            "filter_expr", "attrs", "filter.expr",
            "file", "offset", "limit", "symbols.offset", "symbols.limit",
            "_meta.plugins", "_meta.schema",
            "_mc_processed", "_mc_hint_attached", "_passthrough",
        ],
        "keep": [],
        "omit_empty_channels": True,
        "timeout_only_when_true": True,
        "exit_only_when_nonzero": True,
        "cmd_executed_when_differs": True,
        "ms_threshold_ms": 500,
        "relative_paths": True,
        "inline_max_bytes": 200,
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
    },
}

_CONFIG_CACHE: dict | None = None


def _candidate_paths() -> list[Path]:
    """Пути к файлам конфига в порядке приоритета."""
    paths: list[Path] = []
    env = os.environ.get("MULTI_CLI_CONFIG")
    if env:
        paths.append(Path(env))
    paths.append(Path.cwd() / "multi-cli.json")
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    paths.append(Path(home) / "multi-cli" / "config.json")
    return paths


def load_config(force: bool = False) -> dict:
    """Загрузить конфиг. Кешируется после первого вызова."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and not force:
        return _CONFIG_CACHE

    cfg = dict(DEFAULT_CONFIG)
    for p in _candidate_paths():
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    cfg.update(data)
                    break
            except (json.JSONDecodeError, OSError):
                continue

    for key, val in cfg.items():
        if isinstance(val, str) and key not in ():
            try:
                cfg[key] = int(val)
            except (ValueError, TypeError):
                pass

    _CONFIG_CACHE = cfg
    return cfg


def reset_cache() -> None:
    """Сбросить кеш конфига (для тестов)."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None


def deep_merge(base: dict, over: dict) -> dict:
    """Сливает over поверх base рекурсивно (dict в dict)."""
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings(force: bool = False) -> dict:
    """Конфиг + плагин-оверрайды, сведённые в плоский вид (C1.8).

    cfg["plugins"]["git/status"] = {...} → отдельный ключ "git/status"
    с deep-merge поверх базовых настроек.
    """
    cfg = load_config(force)
    out = dict(cfg)
    overrides = cfg.get("plugins")
    for name, over in (overrides.items() if isinstance(overrides, dict) else ()):
        if isinstance(over, dict):
            out[name] = deep_merge(cfg, over)
    return out

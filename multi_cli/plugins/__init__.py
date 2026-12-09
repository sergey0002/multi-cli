"""multi_cli.plugins — система плагинов (C1).

Публичный API:
  load_manifests(force, strict) — YAML-манифесты (+ валидация, P0)
  manifest_errors()             — ошибки валидации последней загрузки
  match_manifest(cmd)           — specificity-диспетчер
  pre_rewrite(cmd, cfg)         — фаза pre (до subprocess)
  process(row, cfg)             — фаза post (view, метрики, errors)
"""
from ._dispatch import match_manifest, normalize_tokens, tokenize
from ._engine import pre_rewrite, process
from ._manifest import (
    KNOWN_MANIFEST_KEYS,
    ManifestError,
    find_manifest,
    load_manifests,
    manifest_errors,
    reset_cache,
)

__all__ = [
    "load_manifests",
    "find_manifest",
    "manifest_errors",
    "reset_cache",
    "ManifestError",
    "KNOWN_MANIFEST_KEYS",
    "match_manifest",
    "tokenize",
    "normalize_tokens",
    "pre_rewrite",
    "process",
]

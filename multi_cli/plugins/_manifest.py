"""_manifest.py — загрузка и валидация YAML-манифестов плагинов.

Источники (порядок):
  1. MULTI_CLI_PLUGINS env → каталоги с *.yml (через ":")
  2. multi_cli/plugins/*/manifests/*.yml (встроенные манифесты)

Манифест = dict; обязательные поля: name, match.argv_prefix.
Валидация (P0): неизвестный ключ верхнего уровня — ошибка; по умолчанию
манифест всё равно загружается (движок неизвестный ключ игнорирует), а ошибка
попадает в отчёт manifest_errors(). В strict-режиме — исключение ManifestError.
Кеш: load_manifests(force).
"""
import os
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml штатно есть
    yaml = None

_BUILTIN_ROOT = Path(__file__).resolve().parent
_CACHE: list[dict] | None = None
_ERRORS: list[str] = []

#: Допустимые ключи манифеста: текущие встроенные + ключи движка + новые (план 20).
KNOWN_MANIFEST_KEYS: frozenset[str] = frozenset({
    "name", "match", "extends",
    "hint", "hint_ok", "tests", "caption",
    "defaults", "env", "inject",
    "line_ops", "state_machine", "noise_lines",
    "on_empty", "original", "always_view", "handles_failure",
    "view", "preview", "preview_head", "preview_tail", "preview_min_lines",
    "attributes", "attrs", "filter", "chain",
    "capabilities", "children", "table",
})


class ManifestError(ValueError):
    """Ошибка валидации манифеста (strict-режим)."""


def manifest_errors() -> tuple[str, ...]:
    """Ошибки, найденные при последней загрузке манифестов."""
    return tuple(_ERRORS)


def _record(msg: str) -> None:
    _ERRORS.append(msg)


def _validate(data: dict, source: str) -> list[str]:
    """Проверка манифеста; возвращает список проблем (пустой = ок)."""
    problems: list[str] = []
    unknown = sorted(set(data) - KNOWN_MANIFEST_KEYS - {"_source"})
    for key in unknown:
        problems.append(f"{source}: неизвестный ключ манифеста: {key!r}")
    return problems


def _candidate_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get("MULTI_CLI_PLUGINS")
    if env:
        dirs.extend(Path(p) for p in env.split(":") if p)
    if _BUILTIN_ROOT.is_dir():
        for sub in sorted(_BUILTIN_ROOT.iterdir()):
            mdir = sub / "manifests"
            if sub.is_dir() and mdir.is_dir():
                dirs.append(mdir)
    return dirs


def _load_file(path: Path, strict: bool = False) -> dict | None:
    if yaml is None:
        from .. import builtin_snapshot
        data = builtin_snapshot.load(path)
    else:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            msg = f"{path}: не удалось прочитать YAML ({exc.__class__.__name__})"
            if strict:
                raise ManifestError(msg) from exc
            _record(msg)
            return None
    if not isinstance(data, dict):
        msg = f"{path}: манифест должен быть отображением (mapping)"
        if strict:
            raise ManifestError(msg)
        _record(msg)
        return None
    name = data.get("name")
    match = data.get("match")
    if not isinstance(name, str) or not isinstance(match, dict) \
            or not isinstance(match.get("argv_prefix"), list):
        msg = f"{path}: обязательные поля name и match.argv_prefix"
        if strict:
            raise ManifestError(msg)
        _record(msg)
        return None
    problems = _validate(data, str(path))
    if problems:
        if strict:
            raise ManifestError("; ".join(problems))
        _ERRORS.extend(problems)
    data.setdefault("_source", str(path))
    return data


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _resolve_extends(manifests: list[dict]) -> list[dict]:
    """extends: <name> — наследует defaults/line_ops/… от родителя (C2.1)."""
    by_name = {m["name"]: m for m in manifests}
    resolved: list[dict] = []
    for m in manifests:
        parent_name = m.get("extends")
        if not isinstance(parent_name, str) or parent_name not in by_name:
            resolved.append(m)
            continue
        child = {k: v for k, v in m.items() if k != "extends"}
        parent = dict(by_name[parent_name])
        parent.pop("extends", None)
        merged = _deep_merge(parent, child)
        merged["_source"] = m.get("_source", "")
        resolved.append(merged)
    return resolved


def load_manifests(force: bool = False, strict: bool = False) -> list[dict]:
    """Все валидные манифесты, отсортированы по name (детерминизм).

    strict=False (по умолчанию): манифест с неизвестным ключом загружается,
    ошибка доступна через manifest_errors().
    strict=True: первая же проблема — ManifestError.
    """
    global _CACHE, _ERRORS
    if _CACHE is not None and not force and not strict:
        return _CACHE
    _ERRORS = []
    out: list[dict] = []
    for d in _candidate_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.yml")):
            m = _load_file(f, strict=strict)
            if m is not None:
                out.append(m)
    out.sort(key=lambda m: m["name"])
    out = _resolve_extends(out)
    if not strict:
        _CACHE = out
    return out


def find_manifest(name: str, force: bool = False) -> dict | None:
    for m in load_manifests(force):
        if m["name"] == name:
            return m
    return None


def reset_cache() -> None:
    global _CACHE, _ERRORS
    _CACHE = None
    _ERRORS = []

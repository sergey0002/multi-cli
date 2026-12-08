"""_manifest.py — загрузка YAML-манифестов плагинов.

Источники (порядок):
  1. MULTI_CLI_PLUGINS env → каталоги с *.yml (через ":")
  2. multi_cli/plugins/*/manifests/*.yml (встроенные манифесты)

Манифест = dict; обязательные поля: name, match.argv_prefix.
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


def _load_file(path: Path) -> dict | None:
    if yaml is None:
        from .. import builtin_snapshot
        data = builtin_snapshot.load(path)
    else:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            return None
    if not isinstance(data, dict):
        return None
    name = data.get("name")
    match = data.get("match")
    if not isinstance(name, str) or not isinstance(match, dict):
        return None
    if not isinstance(match.get("argv_prefix"), list):
        return None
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


def load_manifests(force: bool = False) -> list[dict]:
    """Все валидные манифесты, отсортированы по name (детерминизм)."""
    global _CACHE
    if _CACHE is not None and not force:
        return _CACHE
    out: list[dict] = []
    for d in _candidate_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.yml")):
            m = _load_file(f)
            if m is not None:
                out.append(m)
    out.sort(key=lambda m: m["name"])
    out = _resolve_extends(out)
    _CACHE = out
    return out


def find_manifest(name: str, force: bool = False) -> dict | None:
    for m in load_manifests(force):
        if m["name"] == name:
            return m
    return None


def reset_cache() -> None:
    global _CACHE
    _CACHE = None

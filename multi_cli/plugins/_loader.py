"""Загрузчик Python-плагинов: drop-in каталоги и встроенные папки (план 21 C2).

Приоритет (конституция 6.36): ``MULTI_CLI_PLUGINS`` → проектный
``<cwd>/.multi-cli/plugins`` → пользовательский
``${XDG_CONFIG_HOME:-~/.config}/multi-cli/plugins`` → встроенные
``multi_cli/plugins/<domain>/<name>/``. Одинаковый ``name`` — побеждает
старший, в отчёте ``shadowed: <name>``.

Rollback-переключатель (не trust-флаг): ``MULTI_CLI_NO_PROJECT_PLUGINS=1``
отключает все drop-in каталоги (env/project/user) и оставляет только
встроенные плагины.

Форма одна: папка с ``plugin.py`` (класс-наследник ``Plugin``). Полное
доверие: код исполняется с правами пользователя, флагов и реестров нет.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

_BUILTIN_ROOT = Path(__file__).resolve().parent


def candidate_dirs() -> list[tuple[str, Path]]:
    """Каталоги загрузки от высшего приоритета к низшему."""
    if os.environ.get("MULTI_CLI_NO_PROJECT_PLUGINS", "").lower() in (
            "1", "on", "true", "yes"):
        return [("builtin", _BUILTIN_ROOT)]
    dirs: list[tuple[str, Path]] = []
    env = os.environ.get("MULTI_CLI_PLUGINS", "")
    for part in env.split(":"):
        if part:
            dirs.append(("env", Path(part)))
    dirs.append(("project", Path.cwd() / ".multi-cli" / "plugins"))
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    dirs.append(("user", Path(xdg) / "multi-cli" / "plugins"))
    dirs.append(("builtin", _BUILTIN_ROOT))
    return dirs


def _plugin_classes(module: Any) -> list[type]:
    from ._pyplugin import Plugin
    out = []
    for value in vars(module).values():
        if (isinstance(value, type) and issubclass(value, Plugin)
                and value is not Plugin
                # только классы, определённые в этом модуле (не импортированные
                # базовые классы вроде GitPlugin)
                and value.__module__ == module.__name__):
            out.append(value)
    return out


def _import_file(path: Path) -> list[type]:
    """Импортировать ``plugin.py`` и вернуть классы-наследники Plugin."""
    import hashlib
    mod_name = f"multi_cli_plugin_{hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:12]}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        return []
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(mod_name, None)
        raise
    return _plugin_classes(module)


def _iter_plugin_files(root: Path):
    """Все ``plugin.py`` под root (включая поддомены)."""
    if not root.is_dir():
        return
    for path in sorted(root.rglob("plugin.py")):
        yield path


def load_plugins(force: bool = False) -> dict:
    """Загрузить плагины из всех каталогов; вернуть отчёт.

    ``{"loaded": {name: origin}, "shadowed": ["name", ...], "errors": [...]}``
    """
    from . import _pyplugin

    if force:
        _pyplugin.PLUGINS.clear()
    report: dict[str, Any] = {"loaded": {}, "shadowed": [], "errors": []}
    seen: set[str] = set()
    for origin, root in candidate_dirs():
        for path in _iter_plugin_files(root):
            try:
                classes = _import_file(path)
            except Exception as exc:
                report["errors"].append(f"{path}: {type(exc).__name__}: {exc}")
                continue
            for cls in classes:
                name = getattr(cls, "name", "") or cls.__name__
                if name in seen:
                    if name not in report["shadowed"]:
                        report["shadowed"].append(name)
                    continue
                try:
                    _pyplugin.register(cls)
                except (TypeError, ValueError) as exc:
                    report["errors"].append(f"{path}: {exc}")
                    continue
                seen.add(name)
                report["loaded"][name] = origin
    return report

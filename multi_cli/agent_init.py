"""agent_init.py — `multi-cli init`: установка хуков multi-cli в настройки агента.

Поддерживается Claude Code (`~/.claude/settings.json` или проектный
`.claude/settings.json` при `--project`): в `hooks.PreToolUse`/`PostToolUse`
добавляются команды `python -m multi_cli.hooks pre|post` с matcher `Bash`.
Команда самодостаточна: содержит `MULTI_CLI_HOOKS=1` и `PYTHONPATH` корня
проекта; чужие настройки и hooks сохраняются, повторный запуск идемпотентен,
`--remove` удаляет только наши записи, `--dry-run` печатает результат без
записи.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

SUPPORTED_AGENTS = ("claude",)
HOOKS_MODULE = "multi_cli.hooks"
_HOOK_EVENTS = (("PreToolUse", "pre"), ("PostToolUse", "post"))


def _root_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def _hook_command(action: str, python: str | None = None) -> str:
    exe = python or sys.executable or "python3"
    parts = ["env", "MULTI_CLI_HOOKS=1", f"PYTHONPATH={_root_dir()}",
             exe, "-m", HOOKS_MODULE, action]
    return " ".join(shlex.quote(part) for part in parts)


def _settings_path(project: bool, explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    if project:
        return Path.cwd() / ".claude" / "settings.json"
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base).expanduser() / "settings.json"


def _load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("settings root must be a JSON object")
    return data


def _is_ours(entry: object) -> bool:
    return (isinstance(entry, dict)
            and isinstance(entry.get("command"), str)
            and HOOKS_MODULE in entry["command"])


def _merge(settings: dict, *, remove: bool,
           python: str | None = None) -> dict:
    out = json.loads(json.dumps(settings))
    hooks = out.get("hooks")
    if hooks is not None and not isinstance(hooks, dict):
        raise ValueError("settings 'hooks' must be an object")
    if remove:
        if isinstance(hooks, dict):
            for event, _action in _HOOK_EVENTS:
                entries = hooks.get(event)
                if not isinstance(entries, list):
                    continue
                kept_entries = []
                for entry in entries:
                    if not isinstance(entry, dict):
                        kept_entries.append(entry)
                        continue
                    inner = entry.get("hooks")
                    if not isinstance(inner, list):
                        kept_entries.append(entry)
                        continue
                    kept = [item for item in inner if not _is_ours(item)]
                    if kept == inner:
                        kept_entries.append(entry)
                    elif kept:
                        kept_entries.append({**entry, "hooks": kept})
                if kept_entries:
                    hooks[event] = kept_entries
                else:
                    hooks.pop(event, None)
            if not hooks:
                out.pop("hooks", None)
        return out
    if hooks is None:
        hooks = {}
        out["hooks"] = hooks
    for event, action in _HOOK_EVENTS:
        entries = hooks.get(event)
        if entries is None:
            entries = []
            hooks[event] = entries
        if not isinstance(entries, list):
            raise ValueError(f"settings hooks.{event} must be an array")
        cmd = _hook_command(action, python)
        found = False
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(
                    entry.get("hooks"), list):
                continue
            for item in entry["hooks"]:
                if _is_ours(item):
                    item["type"] = "command"
                    item["command"] = cmd
                    found = True
        if not found:
            entries.append({"matcher": "Bash",
                            "hooks": [{"type": "command", "command": cmd}]})
    return out


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    mode = 0o600
    if path.exists():
        mode = path.stat().st_mode & 0o777
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="multi-cli",
        description="multi-cli helper commands (init: install agent hooks)")
    sub = parser.add_subparsers(dest="command")
    init = sub.add_parser("init", help="install multi-cli hooks into an agent")
    init.add_argument("--agent", default="claude",
                      help=f"target agent ({', '.join(SUPPORTED_AGENTS)})")
    init.add_argument("--project", action="store_true",
                      help="use project-local .claude/settings.json")
    init.add_argument("--settings", default=None,
                      help="explicit path to settings.json")
    init.add_argument("--remove", action="store_true",
                      help="remove multi-cli hook entries")
    init.add_argument("--dry-run", action="store_true",
                      help="print resulting settings without writing")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command != "init":
        parser.print_help()
        return 2
    if args.agent not in SUPPORTED_AGENTS:
        print(f"multi-cli init: unsupported agent {args.agent!r}; "
              f"supported: {', '.join(SUPPORTED_AGENTS)}", file=sys.stderr)
        return 2
    path = _settings_path(args.project, args.settings)
    try:
        settings = _load_settings(path)
        merged = _merge(settings, remove=args.remove)
    except (OSError, ValueError) as exc:
        print(f"multi-cli init: {path}: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    if args.dry_run:
        sys.stdout.write(text)
        return 0
    try:
        _write_atomic(path, text)
    except OSError as exc:
        print(f"multi-cli init: {path}: {exc}", file=sys.stderr)
        return 1
    action = "removed from" if args.remove else "installed in"
    print(f"multi-cli init: hooks {action} {path}")
    return 0


def main_entry() -> int:
    return main()

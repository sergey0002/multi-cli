"""hooks.py — хуки для агентов (C7, doc/plan/06-integration-metrics.md).

Опционально: MULTI_CLI_HOOKS=1 → включено; иначе НОЛЬ изменений (exit 0,
без вывода). Безопасность: allowlist = «есть Python-плагин», запрет
рекурсии (свой же multi-exec), post не выполняет команды, всегда exit 0.
"""
import json
import os
import sys

HOOK_TIMEOUT = 5


def enabled() -> bool:
    return os.environ.get("MULTI_CLI_HOOKS", "").lower() in ("1", "on", "true")


def allowed(cmd: str) -> bool:
    """Allowlist = команды с Python-плагином (детерминированный матч)."""
    from .plugins import _dispatch, _pyplugin
    if "multi-exec" in cmd or "multi-search" in cmd:
        return False  # рекурсия
    try:
        _pyplugin._ensure_loaded()
        cls = _pyplugin.match(tuple(_dispatch.normalize_tokens(
            _dispatch.tokenize(cmd))))
    except Exception:  # хук не должен ломать агента
        return False
    return cls is not None


def _extract_cmd(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return ""
    cmd = ti.get("command") or ti.get("cmd")
    return cmd if isinstance(cmd, str) else ""


def pre(argv: list[str] | None = None) -> int:
    """PreToolUse: pass-through; при включении логирует deny-причины."""
    if not enabled():
        return 0
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    cmd = _extract_cmd(data)
    if not cmd:
        return 0
    try:
        from . import errlog
        from .plugins import _pre, _metrics
        reason = _pre.deny_reason(cmd)
        if reason:
            errlog.log("hooks", "pre_deny", f"rewrite denied: {reason}",
                       cmd=cmd[:200], reason=reason)
            _metrics.record_hook("pre", payload=data if isinstance(data, dict) else None,
                                 deny_reason=reason)
    except Exception:  # хук не должен ломать агента
        pass
    return 0


def post(argv: list[str] | None = None) -> int:
    """PostToolUse обрабатывает только полученный вывод; команда не запускается."""
    if not enabled():
        return 0
    try:
        data = json.load(sys.stdin)
        cmd = _extract_cmd(data)
        if not cmd or not allowed(cmd):
            return 0
        response = data.get("tool_response")
        if isinstance(response, str):
            out, err, exit_code = response, "", None
        elif isinstance(response, dict):
            out = response.get("stdout")
            err = response.get("stderr", "")
            exit_code = response.get("exitCode", response.get("exit_code"))
            if not isinstance(out, str) or not isinstance(err, str):
                return 0
            if exit_code is not None and (type(exit_code) is not int):
                return 0
        else:
            # Не подменять неизвестный вывод повторным запуском команды.
            return 0
        from uuid import uuid4
        from . import config, plugins, store
        cfg = config.load_settings()
        hook_id = "hook-" + uuid4().hex
        row = {
            "id": hook_id, "cmd": cmd, "cmd_executed": cmd,
            "status": "unknown" if exit_code is None else ("ok" if exit_code == 0 else "error"),
            "exit": exit_code, "ms": 0, "timeout": False,
            "stdout": store.spill(hook_id, "stdout", out),
            "stderr": store.spill(hook_id, "stderr", err),
        }
        row = plugins.process(row, cfg)
        summary = {
            "hook": "multi-cli", "id": hook_id, "cmd": cmd,
            "status": row.get("status"), "exit": row.get("exit"),
            "plugin": (row.get("processing") or {}).get("plugin"),
            "applied": (row.get("processing") or {}).get("applied"),
            "view": (row.get("view") or {}).get("path"),
            "groups": (row.get("groups") or {}).get("path"),
            "errors": row.get("errors"), "hint": row.get("hint", ""),
        }
        for key in ("filter_error", "sidecar_error", "source_error"):
            if row.get(key):
                summary[key] = row[key]
        try:
            from . import rowview
            if rowview.compact_enabled(cfg):
                summary.pop("applied", None)
                summary.pop("plugin", None)
        except Exception:  # pragma: no cover - хук не должен ломать агента
            pass
        sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
        from .plugins import _metrics
        summary_text = json.dumps(summary, ensure_ascii=False) + "\n"
        _metrics.record_hook(
            "post", cfg=cfg, payload=data if isinstance(data, dict) else None,
            bytes_baseline=len(out) + len(err),
            bytes_emitted=len(summary_text),
            tokens_count_baseline=_metrics.tokens_count(out + err),
            tokens_count_emitted=_metrics.tokens_count(summary_text),
            plugin=(row.get("processing") or {}).get("plugin"),
            state=(row.get("processing") or {}).get("state"),
            status=row.get("status"), exit_code=exit_code,
            view=bool(row.get("view")),
        )
    except Exception as e:  # fail-open, including invalid/non-object input
        try:
            from . import errlog
            errlog.log("hooks", "fail_open", f"{type(e).__name__}: {e}")
        except Exception:
            pass
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("pre", "post"):
        sys.stdout.write("Usage: python -m multi_cli.hooks {pre|post}\n")
        return 2
    if argv[0] == "pre":
        return pre()
    return post()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env bash
# multi-cli PreToolUse hook — opt-in: MULTI_CLI_HOOKS=1 (по умолчанию no-op).
# Ставится в settings.json агента; всегда exit 0.
exec python3 -m multi_cli.hooks pre

#!/usr/bin/env bash
# multi-cli PostToolUse hook — opt-in: MULTI_CLI_HOOKS=1 (по умолчанию no-op).
# Обрабатывает уже полученный tool_response, не исполняя команду заново.
exec python3 -m multi_cli.hooks post

#!/usr/bin/env bash
# MCP server suite only. The MCP server needs mcp<2; the gateway needs
# mcp>=2, so this runs in its own venv:
#   python -m venv .venv-mcp && .venv-mcp/bin/pip install -e ./core -e ./mcp "mcp<2" pytest tiktoken
#   .venv-mcp/bin/bash run_tests_mcp.sh
set -euo pipefail
cd "$(dirname "$0")"
echo "=== mcp server tests ==="
python -m pytest mcp/tests -q
echo "MCP SUITE PASSED"

#!/usr/bin/env bash
# multi-search.sh — тонкая обёртка: python3 -m multi_cli.search
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m multi_cli.search "$@"

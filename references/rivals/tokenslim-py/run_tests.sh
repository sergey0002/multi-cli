#!/usr/bin/env bash
# Run every TokenSlim test suite + the runnable benchmarks from the
# merged repo root. Assumes a venv with the four packages installed:
#   python -m venv .venv && .venv/bin/pip install -e ./core -e ./mcp -e ./gateway -e ./langgraph pytest tiktoken "mcp>=2.0" "langchain>=1.0" "langchain-core>=1.0" "langgraph>=1.0"
# NOTE: the MCP server needs mcp<2 while the gateway needs mcp>=2, so
# the MCP suite runs in a separate venv: see run_tests_mcp.sh.
#
# Fixed 2026-12-01 (was a KNOWN FAILURE): with tiktoken installed,
# langgraph/tests/test_middleware.py::test_wrap_tool_call_trims_result_and_keeps_identity
# failed — smart_truncate split "exit_code=137" across the elision
# boundary at a 200-token budget. Root cause was the blind head/tail
# character cuts landing mid-token; the fix snaps the cuts to the nearest
# newline or space (_snap_head_tail in core/src/tokenslim/smart.py).
# It now passes under both counters. See MERGE-PLAN.md § Known issues.
# Exit non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"

echo "=== core unit tests (offline estimator) ==="
TOKENSLIM_NO_TIKTOKEN=1 python -m pytest core/tests/test_tokenslim.py core/tests/test_strong.py core/tests/test_fact_recall.py core/tests/test_json_trim.py core/tests/test_adversarial.py -q

echo "=== core stress tests ==="
python core/tests/stress_test.py

echo "=== core smart tests ==="
python core/tests/smart_test_1_coding.py
python core/tests/smart_test_3_rag.py

echo "=== core realistic benchmark ==="
python core/tests/benchmark_real.py

echo "=== gateway tests ==="
python -m pytest gateway/tests -q

echo "=== gateway demo ==="
python gateway/examples/demo.py

echo "=== langgraph tests ==="
python -m pytest langgraph/tests -q

echo "=== langgraph demo ==="
python langgraph/examples/mini_graph.py

echo "ALL MERGED SUITES PASSED"

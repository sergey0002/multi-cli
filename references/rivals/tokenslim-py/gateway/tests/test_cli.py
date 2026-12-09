"""CLI contract tests: argument errors and unstartable upstreams fail
cleanly on stderr with a non-zero exit, never with a traceback."""

import subprocess
import sys

from conftest import subprocess_env


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "tokenslim_gateway.cli", *args],
        capture_output=True,
        text=True,
        env=subprocess_env(),
        timeout=30,
    )


def test_missing_separator_is_usage_error():
    proc = run_cli("echo", "hello")
    assert proc.returncode == 2
    assert "--" in proc.stderr
    assert proc.stdout == ""


def test_missing_upstream_command_is_usage_error():
    proc = run_cli("--stats", "--")
    assert proc.returncode == 2
    assert "no upstream command" in proc.stderr
    assert proc.stdout == ""


def test_unstartable_upstream_exits_1():
    proc = run_cli("--", "/nonexistent/tokenslim-no-such-binary")
    assert proc.returncode == 1
    assert "could not start upstream" in proc.stderr
    assert proc.stdout == ""


def test_version_and_help_need_no_upstream():
    proc = run_cli("--version")
    assert proc.returncode == 0
    assert "0.1.0" in proc.stdout
    proc = run_cli("--help")
    assert proc.returncode == 0
    assert "tokenslim-gateway" in proc.stdout

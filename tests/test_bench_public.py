"""Публичный бенчмарк golden-корпуса: детерминизм и CLI."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts import bench_public

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bench_public.py"


def test_build_is_deterministic_and_consistent():
    first = bench_public.build()
    second = bench_public.build()
    assert first == second
    t = first["totals"]
    assert t["saved_bytes"] == t["raw_bytes"] - t["view_bytes"]
    assert t["cases"] == sum(p["cases"] for p in first["plugins"])
    assert t["raw_bytes"] == sum(p["raw_bytes"] for p in first["plugins"])
    assert len(first["plugins"]) == 64
    assert all("saved_pct" in p and "saved_vs_baseline_pct" in p
               for p in first["plugins"])


def test_baseline_truncates_long_text():
    text = "\n".join(f"line {i}" for i in range(400)) + "\n"
    out = bench_public._baseline_bytes(text)
    assert out < len(text.encode())
    assert bench_public._baseline_bytes("short\n") == len("short\n")
    assert bench_public._pct(0, 0) == 0.0


def test_render_markdown_contains_tables():
    report = bench_public.build()
    md = bench_public.render_markdown(report)
    assert "## Методика" in md and "## Итого" in md and "## По плагинам" in md
    assert "Saved %" in md and "`git/status`" in md


def test_cli_formats_and_out(tmp_path):
    proc = subprocess.run([sys.executable, str(SCRIPT), "--format", "json"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["schema"] == 1
    md = subprocess.run([sys.executable, str(SCRIPT)],
                        capture_output=True, text=True)
    assert md.returncode == 0 and "# Публичный бенчмарк" in md.stdout
    out = tmp_path / "out.md"
    written = subprocess.run(
        [sys.executable, str(SCRIPT), "--format", "md", "--out", str(out)],
        capture_output=True, text=True)
    assert written.returncode == 0 and out.read_text(encoding="utf-8") == md.stdout


def test_committed_benchmark_is_current():
    proc = subprocess.run([sys.executable, str(SCRIPT), "--check"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "public benchmark: ok" in proc.stdout

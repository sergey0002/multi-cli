"""Достаточность ответов (6.20): агент получает факты из row+view.

Таблица ожиданий — ``scripts/audit_sufficiency.py``; здесь она закреплена
тестами, включая адверсариальные случаи (pipeline скрыл exit code, ошибки
только в stderr, длинные пути).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import audit_sufficiency as suff  # noqa: E402

from multi_cli import rowview, store  # noqa: E402
from multi_cli.plugins import _pyplugin, process  # noqa: E402


def _run(argv, text, exit_=0, err=""):
    ident = "suff-test-" + "-".join(argv).replace("/", "-")[:40]
    row = {"id": ident, "cmd": " ".join(argv), "argv": list(argv),
           "status": "ok" if exit_ == 0 else "error", "exit": exit_,
           "stdout": store.spill(ident, "stdout", text),
           "stderr": store.spill(ident, "stderr", err), "attrs": {}}
    return process(row, {})


def _view(out):
    if not out.get("view"):
        return ""
    return Path(out["view"]["path"]).read_text(encoding="utf-8")


def test_table_covers_all_plugins():
    _pyplugin._ensure_loaded()
    names = {cls.name for cls in _pyplugin.PLUGINS.values()}
    assert set(suff.CASES) == names, sorted(set(suff.CASES) ^ names)


def test_no_sufficiency_gaps():
    assert suff.audit() == []


def test_pipeline_exit_zero_still_reports_failure():
    for argv, text in [(("pytest",), "____ test_x ____\n    assert 0 == 1\n"),
                       (("jest",), "FAIL order.test.js\n")]:
        out = _run(argv, text, exit_=0)
        assert out["processing"]["verdict"] == "failed", argv


def test_stderr_only_failure_has_reason():
    out = _run(("cargo", "build"), "", exit_=1,
               err="error[E0308]: mismatched types\n --> src/main.rs:3:5\n")
    assert out["processing"]["verdict"] == "failed"
    assert "src/main.rs:3:5" in _view(out)


def test_long_path_is_not_truncated_by_answer():
    path = "d" * 300 + "/important.txt"
    out = _run(("git", "status"), f"?? {path}\n")
    assert "important.txt" in _view(out) or not out.get("view")


def test_large_output_has_pointer_or_marker():
    text = "".join(f"src/f{i}.py:{i}:def handler_{i}(error): pass\n"
                   for i in range(500))
    out = _run(("grep", "-n", "error", "src"), text)
    view = _view(out)
    assert "lines omitted" in view or "omitted:" in view


def test_stderr_diagnostics_not_duplicated():
    """streams="both": ошибка уже в тексте — второй раз не вставляется."""
    out = _run(("cargo", "build"), "", exit_=1,
               err="error[E0308]: mismatched types\n --> src/main.rs:3:5\n")
    assert "stderr_diagnostics" not in out["processing"]["applied"]
    assert _view(out).count("mismatched types") == 1


def test_stderr_diagnostics_adds_only_missing_lines():
    out = _run(("cargo", "build"), "", exit_=1,
               err="warning: unused\nerror: boom\n")
    view = _view(out)
    # cut_from_marker(^warning|error) включает stderr-диагностику в digest сразу.
    assert view.count("error: boom") == 1
    assert "warning: unused" in view


def test_compact_projection_drops_duplicate_view():
    """View повторяет инлайн-канал — остаётся более компактная форма."""
    out = _run(("git", "status"), "## main\n M a.py\n")
    row = rowview.project_row(out, {"compact": True})
    assert "stdout" in row and "view" not in row


def test_compact_projection_drops_duplicate_channel():
    out = _run(("git", "status"), "\n" * 30 + " M a.py\n")
    row = rowview.project_row(out, {"compact": True})
    assert "view" in row and "stdout" not in row
    assert "M a.py" in row["view"]["text"]

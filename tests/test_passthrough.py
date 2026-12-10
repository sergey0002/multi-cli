"""4.20: pass-through одиночной короткой команды и условный _meta.hint."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.exec import _apply_passthrough, _needs_output_path

ROOT = Path(__file__).resolve().parents[1]


def _row(tmp_path, monkeypatch, text: str, view: bool = False) -> dict:
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
    meta = store.spill("pt-1", "stdout", text)
    row = {"id": "pt-1", "cmd": "ls", "status": "ok", "exit": 0,
           "stdout": meta, "stderr": {"path": "", "bytes": 0},
           "processing": {"state": "applied", "applied": []},
           "hint": "old hint"}
    if view:
        row["view"] = {"path": "x.view", "bytes": 10}
    return row


def test_passthrough_inlines_short_stdout(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n" * 40)
    _apply_passthrough([row], {"passthrough": {"enabled": True, "max_bytes": 1500}},
                       {"--filter": None})
    assert row["_passthrough_text"] == "a\n" * 40
    assert "path" in row["stdout"]          # полная мета сохранена для --expand
    assert "view" not in row
    assert row["processing"]["state"] == "passthrough_inline"
    assert "passthrough_inline" in row["processing"]["applied"]
    assert row["hint"] == ""
    assert row["_passthrough"] is True


def test_passthrough_skips_when_digest_exists(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n" * 40, view=True)
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--filter": None})
    assert row["stdout"].get("path")
    assert row["view"]["path"] == "x.view"
    assert row["processing"]["state"] == "applied"


@pytest.mark.parametrize("cfg,values,count", [
    ({"passthrough": {"enabled": False}}, {"--filter": None}, 1),
    ({"passthrough": {"enabled": True, "max_bytes": 10}}, {"--filter": None}, 1),
    ({"passthrough": {"enabled": True, "single_position_only": True}},
     {"--filter": None}, 2),
    ({"passthrough": {"enabled": True}}, {"--filter": "|x|"}, 1),
])
def test_passthrough_conditions(tmp_path, monkeypatch, cfg, values, count):
    rows = [_row(tmp_path, monkeypatch, "a\n" * 40) for _ in range(count)]
    for index, row in enumerate(rows):
        row["id"] = f"pt-{index}"
    _apply_passthrough(rows, cfg, values)
    assert all("text" not in row["stdout"] for row in rows)


def test_passthrough_does_not_inline_secrets(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "api_key=sk-1234567890abcdef\n")
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--filter": None})
    assert "text" not in row["stdout"]
    assert row["processing"]["state"] == "applied"


def test_passthrough_detail_full_disables(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n" * 40)
    _apply_passthrough([row], {"passthrough": {"enabled": True}, "_detail": "full"},
                       {"--filter": None})
    assert "text" not in row["stdout"]


def test_needs_output_path():
    assert _needs_output_path({"stdout": {"path": "x", "bytes": 10}}) is True
    assert _needs_output_path({"stdout": {"text": "x", "bytes": 1}}) is False
    assert _needs_output_path({"stdout": {"path": "x"}, "view": {"path": "v"}}) is False
    assert _needs_output_path({"stdout": {"path": "x"}, "_passthrough": True}) is False


def test_cli_single_short_command_is_inline(tmp_path):
    env = {**os.environ, "MULTI_CLI_RESULTS": str(tmp_path / "res"),
           "PYTHONPATH": str(ROOT)}
    proc = subprocess.run(
        [sys.executable, "-m", "multi_cli.exec", "--cmd", "id=ls :: ls doc/state"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    row = next(item for item in rows if item.get("id") == "ls")
    assert "text" in row["stdout"]
    assert "path" not in row["stdout"]
    assert row["processing"]["state"] == "passthrough_inline"
    meta = rows[-1]["_meta"]
    assert "stdout.path" not in meta["hint"]

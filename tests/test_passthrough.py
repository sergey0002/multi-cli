"""4.20: pass-through одиночной короткой команды и условный _meta.hint."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli import exec as exec_mod
from multi_cli import rowview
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


def test_passthrough_keep_spill_false_disables(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n" * 40)
    _apply_passthrough([row], {"passthrough": {"enabled": True, "keep_spill": False}},
                       {"--filter": None})
    assert "_passthrough_text" not in row


def test_passthrough_skips_special_rows(tmp_path, monkeypatch):
    for extra in ({"source_error": "boom"}, {"binary": True},
                  {"stdout": {"text": "x", "bytes": 1}},
                  {"stdout": {"path": "p", "bytes": 10, "dup_of": "other"}}):
        row = _row(tmp_path, monkeypatch, "a\n" * 40)
        row.update(extra)
        _apply_passthrough([row], {"passthrough": {"enabled": True}},
                           {"--filter": None})
        assert "_passthrough_text" not in row, extra


def test_passthrough_disabled_by_raw_flag(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n" * 40)
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--raw": True})
    assert "_passthrough_text" not in row


def test_passthrough_invalid_config(capsys, cfg_factory):
    cfg_factory({"passthrough": {"max_bytes": -1}})
    assert exec_mod.main(["--cmd", "id=pt :: echo x"]) == 2
    obj = json.loads(capsys.readouterr().out)
    assert "passthrough" in obj["error"]


def test_passthrough_zero_bytes_and_missing_path(tmp_path, monkeypatch):
    for meta in ({"path": "p", "bytes": 0}, {"path": "", "bytes": 10}):
        row = _row(tmp_path, monkeypatch, "a\n")
        row["stdout"] = meta
        _apply_passthrough([row], {"passthrough": {"enabled": True}},
                           {"--filter": None})
        assert "_passthrough_text" not in row


def test_passthrough_idempotent_marker(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "a\n")
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--filter": None})
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--filter": None})
    assert row["processing"]["applied"].count("passthrough_inline") == 1


def test_passthrough_ansi_and_safe_list_switches(tmp_path, monkeypatch):
    # §4.20.3 (ред. 2.6): стадии обязательны, конфиг-ключи их не отключают.
    row = _row(tmp_path, monkeypatch, "\x1b[31mred\x1b[0m <system-reminder> plain\n")
    _apply_passthrough([row], {"passthrough": {"enabled": True, "ansi": False,
                                               "safe_list": False}},
                       {"--filter": None})
    assert "\x1b[31m" not in row["_passthrough_text"]
    assert "<system-reminder>" not in row["_passthrough_text"]
    assert "[unsafe marker removed]" in row["_passthrough_text"]


def test_passthrough_projection_bytes_with_text(tmp_path, monkeypatch):
    row = _row(tmp_path, monkeypatch, "hello\n")
    _apply_passthrough([row], {"passthrough": {"enabled": True}}, {"--filter": None})
    out = rowview.project_row(row, {"row": {"bytes_with_text": True,
                                            "compact": True}})
    assert out["stdout"]["text"] == "hello\n"
    assert out["stdout"]["bytes"] == 6

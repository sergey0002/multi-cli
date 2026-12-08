"""test_rowview.py — проекция row/_meta (compact по умолчанию)."""
import json

import pytest

from multi_cli import exec as exec_mod
from multi_cli import rowview


def _parse_stdout(capsys):
    lines = capsys.readouterr().out.strip().split("\n")
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    return rows[:-1], rows[-1]["_meta"]


ROW = {
    "id": "a",
    "cmd": "echo hi",
    "cmd_executed": "echo hi",
    "status": "ok",
    "exit": 0,
    "ms": 1,
    "stdout": {"path": "/tmp/a.stdout", "bytes": 3, "lines": 1, "sha256": "abc"},
    "stderr": {"path": "/tmp/a.stderr", "bytes": 0, "lines": 0, "sha256": "def"},
    "timeout": False,
    "content_hash": "sha256:abc",
    "_explicit_view": True,
    "processing": {"plugin": "generic", "applied": ["ratio_gate"],
                   "defaults_used": False, "ratio": 1.0,
                   "state": "skipped_not_smaller"},
    "view": {"path": "/tmp/a.view", "bytes": 2, "lines": 1, "sha256": "ghi",
             "based_on": "abc", "plugin": "generic", "format": "lines",
             "applied": ["ansi_strip"]},
}

META = {
    "total": 1,
    "failed": 0,
    "hint": "ok",
    "plugins": {"generic": {"count": 1, "tokens_est": 10, "tokens_saved": 3}},
}


def test_default_drops_service_fields():
    out = rowview.project_row(ROW, {})
    assert "sha256" not in out["stdout"] and "sha256" not in out["stderr"]
    assert "sha256" not in out["view"]
    assert "based_on" not in out["view"] and "plugin" not in out["view"]
    assert "format" not in out["view"] and "applied" not in out["view"]
    assert "content_hash" not in out and "_explicit_view" not in out
    assert "ratio" not in out["processing"]
    assert "defaults_used" not in out["processing"]
    assert "state" not in out["processing"]


def test_keeps_agent_relevant_fields():
    out = rowview.project_row(ROW, {})
    assert out["stdout"] == {"path": "/tmp/a.stdout", "bytes": 3, "lines": 1}
    assert out["view"] == {"path": "/tmp/a.view", "bytes": 2, "lines": 1}
    assert out["processing"]["plugin"] == "generic"
    assert out["processing"]["applied"] == ["ratio_gate"]
    assert out["status"] == "ok" and out["exit"] == 0


def test_state_is_kept_unless_skipped_not_smaller():
    row = json.loads(json.dumps(ROW))
    row["processing"]["state"] = "applied"
    assert rowview.project_row(row, {})["processing"]["state"] == "applied"
    for state in ("raw_bypass", "skipped_protected", "failed_fail_open",
                  "skipped_duplicate", "skipped_mtime"):
        row["processing"]["state"] = state
        assert rowview.project_row(row, {})["processing"]["state"] == state


def test_input_row_is_not_mutated():
    before = json.dumps(ROW, sort_keys=True)
    rowview.project_row(ROW, {})
    assert json.dumps(ROW, sort_keys=True) == before


def test_meta_drops_token_counters():
    out = rowview.project_meta(META, {})
    assert out["plugins"] == {"generic": {"count": 1}}
    assert out["total"] == 1 and out["hint"] == "ok"


def test_compact_false_returns_input():
    assert rowview.project_row(ROW, {"row": {"compact": False}}) is ROW
    assert rowview.project_meta(META, {"row": {"compact": False}}) is META


def test_row_mode_overrides_config():
    assert rowview.compact_enabled({"row": {"compact": True}, "_row": "full"}) is False
    assert rowview.compact_enabled({"row": {"compact": False}, "_row": "compact"}) is True


def test_env_overrides_config(monkeypatch):
    monkeypatch.setenv("MULTI_CLI_ROW", "full")
    assert rowview.compact_enabled({"row": {"compact": True}}) is False
    monkeypatch.setenv("MULTI_CLI_ROW", "compact")
    assert rowview.compact_enabled({"row": {"compact": False}}) is True


def test_keep_restores_dropped_path():
    cfg = {"row": {"compact": True, "keep": ["stdout.sha256"]}}
    assert rowview.project_row(ROW, cfg)["stdout"]["sha256"] == "abc"


def test_custom_drop_list_replaces_default():
    cfg = {"row": {"compact": True, "drop": ["processing.applied"]}}
    out = rowview.project_row(ROW, cfg)
    assert "applied" not in out["processing"]
    assert out["stdout"]["sha256"] == "abc"


def test_wildcard_and_nested_paths():
    row = {"groups": {"a": {"sha256": "x", "bytes": 1}}}
    cfg = {"row": {"compact": True, "drop": ["groups.*.sha256"]}}
    assert rowview.project_row(row, cfg) == {"groups": {"a": {"bytes": 1}}}


@pytest.mark.parametrize("cfg,message", [
    ({"row": []}, "row must be an object"),
    ({"row": {"compact": "yes"}}, "row.compact must be a boolean"),
    ({"row": {"drop": "sha256"}}, "row.drop must be an array of nonempty strings"),
    ({"row": {"keep": [1]}}, "row.keep must be an array of nonempty strings"),
])
def test_validate_rejects_bad_config(cfg, message):
    assert rowview.validate(cfg) == message


def test_validate_accepts_absent_and_valid():
    assert rowview.validate({}) is None
    assert rowview.validate({"row": {"compact": False, "drop": [], "keep": []}}) is None


def test_cli_compact_by_default(capsys):
    assert exec_mod.main(["--cmd", "id=a :: echo hi"]) == 0
    rows, meta = _parse_stdout(capsys)
    assert "sha256" not in rows[0]["stdout"]
    assert "ratio" not in rows[0]["processing"]
    assert meta["plugins"] == {"generic": {"count": 1}}


def test_cli_row_full_keeps_everything(capsys):
    assert exec_mod.main(["--row", "full", "--cmd", "id=a :: echo hi"]) == 0
    rows, meta = _parse_stdout(capsys)
    assert rows[0]["stdout"]["sha256"]
    assert rows[0]["processing"]["ratio"] == 1.0
    assert "tokens_est" in meta["plugins"]["generic"]


def test_cli_rejects_bad_row_mode(capsys):
    assert exec_mod.main(["--row", "weird", "--cmd", "id=a :: echo hi"]) == 2
    assert "bad --row" in capsys.readouterr().err


def test_cli_rejects_bad_row_config(capsys, cfg_factory):
    cfg_factory({"row": {"compact": "yes"}})
    assert exec_mod.main(["--cmd", "id=a :: echo hi"]) == 2
    assert "row.compact must be a boolean" in capsys.readouterr().err


def test_cli_gain_uses_full_rows(capsys):
    assert exec_mod.main(["--gain", "--cmd", "id=a :: echo hi"]) == 0
    _, meta = _parse_stdout(capsys)
    assert meta["gain"]["raw_tokens"] >= 0
    assert "tokens_saved" not in meta["plugins"]["generic"]


def test_engine_and_expand_still_verify_hashes(capsys, tmp_path):
    """Проекция не трогает spill: --expand отдаёт сохранённые байты."""
    assert exec_mod.main(["--cmd", "id=rv :: echo hi"]) == 0
    _parse_stdout(capsys)
    assert exec_mod.main(["--expand", "rv", "--text"]) == 0
    assert capsys.readouterr().out.strip() == "hi"


def _hook_post(capsys, monkeypatch):
    import io

    from multi_cli import hooks

    monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({
        "tool_input": {"command": "git status"},
        "tool_response": {"stdout": "On branch master\n", "stderr": "",
                          "exitCode": 0},
    })))
    assert hooks.post() == 0
    return json.loads(capsys.readouterr().out)


def test_hook_summary_hides_applied_by_default(capsys, monkeypatch):
    summary = _hook_post(capsys, monkeypatch)
    assert summary["hook"] == "multi-cli"
    assert "applied" not in summary


def test_hook_summary_keeps_applied_in_full_mode(capsys, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_ROW", "full")
    summary = _hook_post(capsys, monkeypatch)
    assert isinstance(summary["applied"], list)

"""`multi-cli init`: установка хуков в настройки агента (merge/remove/dry-run)."""
from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from multi_cli import agent_init


def test_hook_command_quotes_and_fallback(monkeypatch):
    cmd = agent_init._hook_command("post", python="/tmp/my python/bin/python")
    assert "MULTI_CLI_HOOKS=1" in cmd
    assert "multi_cli.hooks post" in cmd
    assert "'/tmp/my python/bin/python'" in cmd
    cmd2 = agent_init._hook_command("pre")
    assert "-m multi_cli.hooks pre" in cmd2
    monkeypatch.setattr(agent_init.sys, "executable", "")
    assert " python3 -m multi_cli.hooks pre" in agent_init._hook_command("pre")


def test_settings_path_resolution(tmp_path, monkeypatch):
    explicit = tmp_path / "custom.json"
    assert agent_init._settings_path(False, str(explicit)) == explicit
    monkeypatch.chdir(tmp_path)
    assert agent_init._settings_path(True, None) == (
        tmp_path / ".claude" / "settings.json")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert agent_init._settings_path(False, None) == tmp_path / "cfg" / "settings.json"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert agent_init._settings_path(False, None) == (
        tmp_path / "home" / ".claude" / "settings.json")


def test_load_settings_errors(tmp_path):
    missing = tmp_path / "none.json"
    assert agent_init._load_settings(missing) == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON"):
        agent_init._load_settings(bad)
    arr = tmp_path / "arr.json"
    arr.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        agent_init._load_settings(arr)


def test_merge_install_preserves_and_is_idempotent():
    original = {
        "model": "opus",
        "hooks": {
            "PreToolUse": [
                "weird-entry",
                {"matcher": "Read", "hooks": [{"type": "command",
                                               "command": "echo read"}]},
                {"matcher": "Bash", "hooks": [{"type": "command",
                                               "command": "multi_cli.hooks old"}]},
            ],
            "PostToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "multi_cli.hooks post"},
                {"type": "command", "command": "echo other"}]}],
        },
    }
    once = agent_init._merge(original, remove=False, python="/usr/bin/python3")
    assert once["model"] == "opus"
    pre = once["hooks"]["PreToolUse"]
    assert "weird-entry" in pre
    assert any(e.get("matcher") == "Read" for e in pre if isinstance(e, dict))
    bash_pre = [e for e in pre if isinstance(e, dict)
                and e.get("matcher") == "Bash"][0]
    assert len(bash_pre["hooks"]) == 1
    assert "/usr/bin/python3" in bash_pre["hooks"][0]["command"]
    assert bash_pre["hooks"][0]["type"] == "command"
    post = once["hooks"]["PostToolUse"]
    assert len(post[0]["hooks"]) == 2  # ours + чужой сохранён
    twice = agent_init._merge(once, remove=False, python="/usr/bin/python3")
    assert twice == once


def test_merge_install_creates_hooks_sections():
    out = agent_init._merge({"theme": "dark"}, remove=False)
    assert out["theme"] == "dark"
    for event in ("PreToolUse", "PostToolUse"):
        entry = out["hooks"][event][0]
        assert entry["matcher"] == "Bash"
        assert entry["hooks"][0]["type"] == "command"
        assert "MULTI_CLI_HOOKS=1" in entry["hooks"][0]["command"]


def test_merge_removes_only_ours():
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [
                    {"type": "command", "command": "env multi_cli.hooks pre"},
                    {"type": "command", "command": "echo keep"}]},
                {"matcher": "Write", "hooks": [
                    {"type": "command", "command": "echo untouched"}]},
                {"matcher": "Read", "hooks": "not-a-list"},
                "plain",
            ],
            "Stop": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "multi_cli.hooks post"}]}],
        },
    }
    out = agent_init._merge(settings, remove=True)
    pre = out["hooks"]["PreToolUse"]
    assert len(pre) == 4
    assert pre[0]["hooks"] == [{"type": "command", "command": "echo keep"}]
    assert pre[1] == {"matcher": "Write", "hooks": [
        {"type": "command", "command": "echo untouched"}]}
    assert pre[2]["hooks"] == "not-a-list"
    assert pre[3] == "plain"
    assert out["hooks"]["Stop"] == [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": "multi_cli.hooks post"}]}]  # не наш event
    simple = {"hooks": {"PreToolUse": [
        {"matcher": "Bash", "hooks": [
            {"type": "command", "command": "multi_cli.hooks pre"}]}]}}
    assert agent_init._merge(simple, remove=True) == {}


def test_merge_remove_without_hooks_or_non_list_event():
    assert agent_init._merge({"a": 1}, remove=True) == {"a": 1}
    settings = {"hooks": {"PreToolUse": "not-a-list",
                          "PostToolUse": [{"matcher": "Bash", "hooks": [
                              {"type": "command", "command": "multi_cli.hooks post"}]}]}}
    assert agent_init._merge(settings, remove=True) == {"hooks": {
        "PreToolUse": "not-a-list"}}


def test_merge_validation_errors():
    with pytest.raises(ValueError, match="'hooks' must be an object"):
        agent_init._merge({"hooks": []}, remove=False)
    with pytest.raises(ValueError, match="hooks.PreToolUse must be an array"):
        agent_init._merge({"hooks": {"PreToolUse": {}}}, remove=False)


def test_write_atomic_modes(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    agent_init._write_atomic(path, "{}\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.chmod(0o644)
    agent_init._write_atomic(path, '{"a": 1}\n')
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert json.loads(path.read_text()) == {"a": 1}


def test_main_dry_run_install_remove(tmp_path, capsys, monkeypatch):
    settings = tmp_path / ".claude" / "settings.json"
    base = ["init", "--settings", str(settings)]
    assert agent_init.main(base + ["--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "hooks" in out and not settings.exists()
    assert agent_init.main(base) == 0
    assert "installed in" in capsys.readouterr().out
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert len(data["hooks"]["PreToolUse"]) == 1
    assert agent_init.main(base + ["--remove"]) == 0
    assert "removed from" in capsys.readouterr().out
    assert json.loads(settings.read_text(encoding="utf-8")) == {}
    assert agent_init.main_entry.__module__ == "multi_cli.agent_init"


def test_main_errors_and_usage(tmp_path, capsys, monkeypatch):
    assert agent_init.main([]) == 2
    assert "usage: multi-cli" in capsys.readouterr().out.lower()
    assert agent_init.main(["init", "--agent", "unknown"]) == 2
    assert "unsupported agent" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    assert agent_init.main(["init", "--settings", str(bad)]) == 1
    assert "invalid JSON" in capsys.readouterr().err
    hooks_bad = tmp_path / "hooks.json"
    hooks_bad.write_text('{"hooks": []}', encoding="utf-8")
    assert agent_init.main(["init", "--settings", str(hooks_bad)]) == 1
    assert "must be an object" in capsys.readouterr().err
    monkeypatch.setattr(agent_init, "_write_atomic",
                        lambda path, text: (_ for _ in ()).throw(OSError("disk")))
    target = tmp_path / "out.json"
    assert agent_init.main(["init", "--settings", str(target)]) == 1
    assert "disk" in capsys.readouterr().err
    monkeypatch.setattr(agent_init, "_load_settings",
                        lambda path: (_ for _ in ()).throw(OSError("read")))
    assert agent_init.main(["init", "--settings", str(target)]) == 1
    assert "read" in capsys.readouterr().err
    monkeypatch.setattr(agent_init, "_load_settings", lambda path: {})
    monkeypatch.setattr(sys, "argv", ["multi-cli"])
    assert agent_init.main_entry() == 2

"""C2 — загрузчик drop-in и встроенных папок плагинов."""
from __future__ import annotations

import textwrap

import pytest

from multi_cli.plugins import _loader, _pyplugin

PLUGIN = textwrap.dedent("""
    from multi_cli.plugins import Plugin

    class Hello(Plugin):
        name = "dropin/hello"
        argv_prefix = ("hello",)

        def transform(self, doc):
            return doc.replace("hi " + doc.text)
""")


def _write_plugin(root, domain: str, body: str = PLUGIN) -> None:
    folder = root / domain / "hello"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.py").write_text(body, encoding="utf-8")


@pytest.fixture(autouse=True)
def _clean():
    _pyplugin.reset()
    yield
    _pyplugin.reset()


def test_load_project_dropin(tmp_path):
    _write_plugin(tmp_path / ".multi-cli" / "plugins", "demo")
    report = _loader.load_plugins(force=True)
    assert report["loaded"].get("dropin/hello") == "project"
    assert report["errors"] == []
    assert _pyplugin.match(("hello", "x")) is not None


def test_priority_and_shadowing(tmp_path, monkeypatch):
    user_dir = tmp_path / "xdg" / "multi-cli" / "plugins"
    _write_plugin(user_dir, "demo")
    _write_plugin(tmp_path / ".multi-cli" / "plugins", "demo")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    report = _loader.load_plugins(force=True)
    assert report["loaded"]["dropin/hello"] == "project"
    assert report["shadowed"] == ["dropin/hello"]


def test_env_dir_has_highest_priority(tmp_path, monkeypatch):
    env_root = tmp_path / "envplugins"
    _write_plugin(env_root, "demo")
    _write_plugin(tmp_path / ".multi-cli" / "plugins", "demo")
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(env_root))
    report = _loader.load_plugins(force=True)
    assert report["loaded"]["dropin/hello"] == "env"


def test_syntax_error_reported_not_raised(tmp_path):
    folder = tmp_path / ".multi-cli" / "plugins" / "bad" / "x"
    folder.mkdir(parents=True)
    (folder / "plugin.py").write_text("def broken(:\n", encoding="utf-8")
    report = _loader.load_plugins(force=True)
    assert report["errors"]
    assert "bad" in report["errors"][0]


def test_builtin_scan_reports_nothing_extra():
    report = _loader.load_plugins(force=True)
    assert report["loaded"].get("dropin/hello") is None


def test_no_project_plugins_kill_switch(tmp_path, monkeypatch):
    """Rollback: MULTI_CLI_NO_PROJECT_PLUGINS=1 оставляет только builtin."""
    _write_plugin(tmp_path / ".multi-cli" / "plugins", "demo")
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(tmp_path / "envplugins"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MULTI_CLI_NO_PROJECT_PLUGINS", "1")
    assert [origin for origin, _ in _loader.candidate_dirs()] == ["builtin"]
    report = _loader.load_plugins(force=True)
    assert "dropin/hello" not in report["loaded"]
    assert all(origin == "builtin" for origin in report["loaded"].values())
    assert _pyplugin.match(("hello", "x")) is None

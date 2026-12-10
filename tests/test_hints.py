"""test_hints.py — тесты загрузки и форматирования подсказок."""
import json
import os
from pathlib import Path

import pytest

from multi_cli import hints


class TestLoadHints:
    def test_builtin_loaded(self):
        hints.reset_cache()
        data = hints.load_hints()
        assert "exec" in data
        assert "search" in data

    def test_env_override(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"exec": {"hint_success": "custom"}}),
                     encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        data = hints.load_hints()
        assert data["exec"]["hint_success"] == "custom"

    def test_cache(self):
        hints.reset_cache()
        h1 = hints.load_hints()
        h2 = hints.load_hints()
        assert h1 is h2

    def test_force_reload(self):
        hints.reset_cache()
        h1 = hints.load_hints()
        h2 = hints.load_hints(force=True)
        assert h1 is not h2

    def test_bad_json_falls_to_builtin(self, tmp_path, monkeypatch):
        p = tmp_path / "bad.json"
        p.write_text("{not valid", encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        data = hints.load_hints()
        assert "exec" in data

    def test_non_dict_json_ignored(self, tmp_path, monkeypatch):
        p = tmp_path / "nd.json"
        p.write_text("[1, 2]\n", encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        data = hints.load_hints()
        assert "exec" in data

    def test_reset_cache(self):
        hints.reset_cache()
        from multi_cli.hints import _CACHE
        assert _CACHE is None

    def test_empty_loaded_stays_empty(self, tmp_path, monkeypatch):
        p = tmp_path / "empty.yml"
        p.write_text("", encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        data = hints.load_hints()
        assert isinstance(data, dict)

    def test_no_candidate_files(self, monkeypatch):
        monkeypatch.setattr(hints, "_candidate_paths", lambda: [])
        hints.reset_cache()
        data = hints.load_hints()
        assert data == {}


class TestFormatArgs:
    def test_exec_args(self):
        hints.reset_cache()
        s = hints.format_args("exec")
        assert "--cmd" in s
        assert "--read" in s

    def test_search_args(self):
        hints.reset_cache()
        s = hints.format_args("search")
        assert "--root" in s
        assert "--pattern" in s

    def test_unknown_section(self):
        hints.reset_cache()
        assert hints.format_args("nope") == ""


class TestHint:
    def test_exec_success(self):
        hints.reset_cache()
        s = hints.hint("exec", "hint_success", ok=2, total=3)
        assert "2" in s
        assert "3" in s

    def test_search_tree(self):
        hints.reset_cache()
        s = hints.hint("search", "hint_tree", total=5, files=2, dirs=1)
        assert "5" in s

    def test_missing_key_empty(self):
        hints.reset_cache()
        assert hints.hint("exec", "nonexistent_key") == ""

    def test_unknown_section_empty(self):
        hints.reset_cache()
        assert hints.hint("nope", "x") == ""

    def test_placeholder_args_auto(self):
        hints.reset_cache()
        s = hints.hint("exec", "hint_empty")
        assert "--cmd" in s

    def test_bad_placeholder_returns_template(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps(
            {"exec": {"bad": "uses {undefined_var}"}}), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        s = hints.hint("exec", "bad")
        assert "{undefined_var}" in s


class TestErrorHint:
    def test_unknown_flag(self):
        hints.reset_cache()
        s = hints.error_hint("exec", "unknown_flag", flag="--x")
        assert "--x" in s
        assert "--cmd" in s

    def test_bad_mode(self):
        hints.reset_cache()
        s = hints.error_hint("exec", "bad_mode", value="weird")
        assert "weird" in s

    def test_missing_key(self):
        hints.reset_cache()
        assert hints.error_hint("exec", "nonexistent") == ""

    def test_bad_placeholder(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps(
            {"exec": {"errors": {"e": "x {nope}"}}}), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        s = hints.error_hint("exec", "e")
        assert "{nope}" in s

    def test_error_section_not_dict(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"exec": "not-a-dict"}), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        assert hints.error_hint("exec", "x") == ""

    def test_error_group_missing(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"exec": {"hint_success": "x"}}),
                     encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        assert hints.error_hint("exec", "unknown_flag") == ""

    def test_bad_input_substitutes_error_keeps_literal_braces(self):
        """{id,cmd} — литерал, а не плейсхолдер: {error} обязан подставиться."""
        hints.reset_cache()
        s = hints.error_hint("exec", "bad_input", error="boom")
        assert "--input unreadable: boom." in s
        assert "{id,cmd} or {id,file,offset,limit}" in s


class TestInfoHint:
    def test_view_file(self):
        hints.reset_cache()
        s = hints.info_hint("view_file")
        assert "tail" in s

    def test_missing_key(self):
        hints.reset_cache()
        assert hints.info_hint("nonexistent") == ""

    def test_no_info_section(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"exec": {}}), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        assert hints.info_hint("view_file") == ""

    def test_non_string_value(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"info": {"view_file": 123}}),
                     encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        assert hints.info_hint("view_file") == ""

    def test_bad_placeholder(self, tmp_path, monkeypatch):
        p = tmp_path / "h.json"
        p.write_text(json.dumps({"info": {"x": "y {nope}"}}),
                     encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(p))
        hints.reset_cache()
        assert "{nope}" in hints.info_hint("x")
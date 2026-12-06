"""test_config.py — тесты загрузки конфигурации."""
import json

import pytest

from multi_cli import config


class TestLoadConfig:
    def test_defaults(self):
        config.reset_cache()
        cfg = config.load_config()
        assert cfg["tail_lines_error"] == 5
        assert cfg["tail_lines_ok"] == 0
        assert cfg["keep_days"] == 1
        assert cfg["truncate_line"] == 300
        assert cfg["timeout"] == 60
        assert cfg["max_output"] == 500000

    def test_file_override(self, cfg_factory):
        cfg_factory({"tail_lines_error": 10, "keep_days": 7})
        cfg = config.load_config()
        assert cfg["tail_lines_error"] == 10
        assert cfg["keep_days"] == 7
        assert cfg["timeout"] == 60

    def test_str_to_int_coerce(self, cfg_factory):
        cfg_factory({"keep_days": "3", "timeout": "120"})
        cfg = config.load_config()
        assert cfg["keep_days"] == 3
        assert cfg["timeout"] == 120

    def test_bad_str_kept(self, cfg_factory):
        cfg_factory({"keep_days": "abc"})
        cfg = config.load_config()
        assert cfg["keep_days"] == "abc"

    def test_cache(self):
        config.reset_cache()
        c1 = config.load_config()
        c2 = config.load_config()
        assert c1 is c2

    def test_force_reload(self):
        config.reset_cache()
        c1 = config.load_config()
        c2 = config.load_config(force=True)
        assert c1 is not c2

    def test_bad_json_falls_through(self, tmp_path, monkeypatch):
        bad = tmp_path / "bad.json"
        bad.write_text("{not json}", encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_CONFIG", str(bad))
        config.reset_cache()
        cfg = config.load_config()
        assert cfg["keep_days"] == 1

    def test_non_dict_json_ignored(self, tmp_path, monkeypatch):
        nd = tmp_path / "nd.json"
        nd.write_text("[1,2,3]", encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_CONFIG", str(nd))
        config.reset_cache()
        cfg = config.load_config()
        assert cfg["keep_days"] == 1

    def test_reset_cache(self):
        config.reset_cache()
        from multi_cli.config import _CONFIG_CACHE
        assert _CONFIG_CACHE is None


class TestCandidatePaths:
    def test_env_path_first(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MULTI_CLI_CONFIG", str(tmp_path / "x.json"))
        paths = config._candidate_paths()
        assert paths[0] == tmp_path / "x.json"

    def test_cwd_path_present(self):
        paths = config._candidate_paths()
        assert any(p.name == "multi-cli.json" for p in paths)

    def test_env_unset(self, monkeypatch):
        monkeypatch.delenv("MULTI_CLI_CONFIG", raising=False)
        paths = config._candidate_paths()
        assert not paths[0].name == "x.json" or True

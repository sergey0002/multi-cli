"""Опции конфига `raw.plugins` и `info_messages`."""
import json

import pytest

from multi_cli import exec as exec_mod
from multi_cli import rowview


def _parse(capsys):
    lines = [json.loads(ln) for ln in capsys.readouterr().out.strip().split("\n")
             if ln.strip()]
    return lines[:-1], lines[-1]["_meta"]


class TestRawPluginsHelper:
    def test_helper_branches(self):
        assert exec_mod._raw_plugins_enabled({}) is False
        assert exec_mod._raw_plugins_enabled({"raw": {"plugins": False}}) is False
        assert exec_mod._raw_plugins_enabled({"raw": {"plugins": True}}) is True


class TestRawPluginsCmd:
    def test_post_processing_kept(self, capsys, cfg_factory):
        cfg_factory({"raw": {"plugins": True}})
        code = exec_mod.main(["--raw", "--cmd", "id=rp1 :: printf 'ERROR: boom\\n'"])
        rows, meta = _parse(capsys)
        assert code == 0
        assert meta["raw_bypass"] is True
        assert rows[0].get("processing", {}).get("state") != "raw_bypass"
        assert rows[0]["errors"]["count"] == 1

    def test_rewrite_still_bypassed(self, capsys, cfg_factory):
        cfg_factory({"raw": {"plugins": True}})
        exec_mod.main(["--raw", "--row", "full", "--cmd", "id=rp2 :: git status"])
        rows, _ = _parse(capsys)
        assert rows[0]["cmd_executed"] == rows[0]["cmd"]
        assert "defaults:" not in " ".join(rows[0]["processing"]["applied"])

    def test_default_keeps_raw_bypass(self, capsys, cfg_factory):
        cfg_factory({})
        code = exec_mod.main(["--raw", "--cmd", "id=rp3 :: printf 'ERROR: boom\\n'"])
        rows, _ = _parse(capsys)
        assert code == 0
        assert rows[0]["processing"]["state"] == "raw_bypass"
        assert "errors" not in rows[0]


class TestRawPluginsRead:
    def test_read_post_processing_kept(self, capsys, cfg_factory, tmp_path):
        cfg_factory({"raw": {"plugins": True}})
        src = tmp_path / "src.txt"
        src.write_text("alpha\nbeta\n", encoding="utf-8")
        code = exec_mod.main(["--raw", "--read", f"id=rr1 :: {src}"])
        rows, _ = _parse(capsys)
        assert code == 0
        assert rows[0].get("processing", {}).get("state") != "raw_bypass"

    def test_signatures_post_processing_kept(self, capsys, cfg_factory, tmp_path):
        cfg_factory({"raw": {"plugins": True}})
        src = tmp_path / "mod.py"
        src.write_text("def one():\n    return 1\n", encoding="utf-8")
        code = exec_mod.main(["--raw", "--read", f"id=rr2 :: {src} signatures"])
        rows, _ = _parse(capsys)
        assert code == 0
        assert rows[0].get("processing", {}).get("state") != "raw_bypass"
        assert "symbols" in rows[0]


class TestValidation:
    @pytest.mark.parametrize("cfg,text", [
        ({"raw": []}, "raw must be an object"),
        ({"raw": {"plugins": "yes"}}, "raw must be an object"),
        ({"info_messages": "yes"}, "info_messages must be a boolean"),
    ])
    def test_invalid_config(self, capsys, cfg_factory, cfg, text):
        cfg_factory(cfg)
        assert exec_mod.main(["--cmd", "id=v1 :: echo x"]) == 2
        obj = json.loads(capsys.readouterr().out)
        assert text in obj["error"]


class TestInfoMessages:
    def test_resolve_forces_hint_settings(self):
        settings = rowview.resolve({"info_messages": True})
        assert settings["success_hint"] is True
        assert settings["row_hint_only_on_failure"] is False

    def test_resolve_default_untouched(self):
        settings = rowview.resolve({})
        assert settings["success_hint"] is True
        assert settings["row_hint_only_on_failure"] is False

    def test_meta_hint_on_success(self, capsys, cfg_factory):
        cfg_factory({"info_messages": True})
        code = exec_mod.main(["--cmd", "id=im1 :: echo hi"])
        _, meta = _parse(capsys)
        assert code == 0
        assert meta.get("hint")

    def test_success_diagnostics_sidecar(self, capsys, cfg_factory):
        cfg_factory({"info_messages": True})
        code = exec_mod.main(["--cmd", "id=im2 :: printf 'collected 2 failed\\n'"])
        rows, _ = _parse(capsys)
        assert code == 0
        assert rows[0]["errors"]["count"] == 1

    def test_success_diagnostics_hidden_by_default(self, capsys, cfg_factory):
        # §2.5: sidecar индексируется всегда; на успехе без info_messages
        # SUMMARY в публикуемый вывод не впрыскивается (диагностика скрыта в view).
        cfg_factory({})
        code = exec_mod.main(["--cmd", "id=im3 :: printf 'collected 2 failed\\n'"])
        rows, _ = _parse(capsys)
        assert code == 0
        assert rows[0]["errors"]["count"] == 1
        assert "SUMMARY" not in rows[0]["stdout"].get("text", "")


class TestTailLinesThreshold:
    def test_line_count(self):
        assert exec_mod._line_count("") == 0
        assert exec_mod._line_count("a\n") == 1
        assert exec_mod._line_count("a\nb") == 2

    def test_tail_when_longer_than_threshold(self):
        row = exec_mod._run_cmd(
            "tt1", "printf 'a\\nb\\nc\\nd\\n'",
            {"timeout": 10, "tail_lines_ok": 2, "truncate_line": 300},
        )
        assert "c" in row["stdout"]["tail"] and "d" in row["stdout"]["tail"]

    def test_no_tail_when_within_threshold(self):
        row = exec_mod._run_cmd(
            "tt2", "printf 'a\\nb\\nc\\n'",
            {"timeout": 10, "tail_lines_ok": 2, "truncate_line": 300},
        )
        assert "tail" not in row["stdout"]

    def test_explicit_threshold(self):
        row = exec_mod._run_cmd(
            "tt3", "printf 'a\\nb\\n'",
            {"timeout": 10, "tail_lines_ok": 1, "tail_lines_threshold": 1,
             "truncate_line": 300},
        )
        assert "b" in row["stdout"]["tail"]

    def test_stderr_tail_on_success(self):
        row = exec_mod._run_cmd(
            "tt4", "printf 'e1\\ne2\\ne3\\ne4\\n' >&2",
            {"timeout": 10, "tail_lines_ok": 1, "truncate_line": 300},
        )
        assert row["status"] == "ok"
        assert "e4" in row["stderr"]["tail"]

    def test_disabled_without_tail_lines_ok(self):
        row = exec_mod._run_cmd(
            "tt5", "printf 'a\\nb\\nc\\nd\\n'", {"timeout": 10})
        assert "tail" not in row["stdout"]

    @pytest.mark.parametrize("value", [-1, "abc", True])
    def test_invalid_threshold(self, capsys, cfg_factory, value):
        cfg_factory({"tail_lines_threshold": value})
        assert exec_mod.main(["--cmd", "id=tt6 :: echo x"]) == 2
        obj = json.loads(capsys.readouterr().out)
        assert "tail_lines_threshold" in obj["error"]


class TestHintTipBranch:
    def test_failed_without_view_file_tip(self, capsys, monkeypatch):
        from multi_cli import hints
        monkeypatch.setattr(hints, "info_hint", lambda key: "")
        assert exec_mod.main(["--cmd", "id=hb1 :: exit 1"]) == 1

"""test_errlog.py — тесты журнала ошибок оболочки."""
import datetime
import json
from pathlib import Path

from multi_cli import errlog


class TestLogPath:
    def test_env_override(self, tmp_path, monkeypatch):
        p = tmp_path / "custom.log"
        monkeypatch.setenv("MULTI_CLI_ERROR_LOG", str(p))
        assert errlog._log_path() == p

    def test_tmp_env(self, tmp_path, monkeypatch):
        monkeypatch.delenv("MULTI_CLI_ERROR_LOG", raising=False)
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
        p = errlog._log_path()
        today = datetime.date.today().isoformat()
        assert p == tmp_path / "spill" / today / "errors.log"

    def test_default_cwd(self, tmp_path, monkeypatch):
        monkeypatch.delenv("MULTI_CLI_ERROR_LOG", raising=False)
        monkeypatch.delenv("MULTI_CLI_RESULTS", raising=False)
        monkeypatch.chdir(tmp_path)
        p = errlog._log_path()
        today = datetime.date.today().isoformat()
        assert p == tmp_path / "cli-results" / today / "errors.log"


class TestLog:
    def test_writes_jsonl(self, tmp_path, monkeypatch):
        p = tmp_path / "errors.log"
        monkeypatch.setenv("MULTI_CLI_ERROR_LOG", str(p))
        errlog.log("exec", "usage_error", "boom", id="x")
        rec = json.loads(p.read_text().strip())
        assert rec["tool"] == "exec"
        assert rec["kind"] == "usage_error"
        assert rec["message"] == "boom"
        assert rec["id"] == "x"
        assert "ts" in rec

    def test_append(self, tmp_path, monkeypatch):
        p = tmp_path / "errors.log"
        monkeypatch.setenv("MULTI_CLI_ERROR_LOG", str(p))
        errlog.log("exec", "a", "m1")
        errlog.log("search", "b", "m2")
        lines = p.read_text().strip().split("\n")
        assert len(lines) == 2

    def test_write_failure_silent(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_ERROR_LOG", "/nonexistent_dir/x/y.log")
        errlog.log("exec", "k", "m")


class TestDatedLog:
    def test_log_lives_in_day_dir_and_expires_with_it(self, tmp_path, monkeypatch):
        from multi_cli import store

        monkeypatch.delenv("MULTI_CLI_ERROR_LOG", raising=False)
        root = tmp_path / "spill"
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(root))
        errlog.log("exec", "usage_error", "boom")
        today = datetime.date.today().isoformat()
        assert (root / today / "errors.log").is_file()
        assert not (root / "errors.log").exists()

        old = (datetime.date.today() - datetime.timedelta(days=5)).isoformat()
        old_dir = root / old
        old_dir.mkdir(parents=True)
        (old_dir / "errors.log").write_text("{}\n")
        assert store.cleanup(1, root=root) == 1
        assert not old_dir.exists()
        assert (root / today / "errors.log").is_file()

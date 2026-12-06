"""test_store.py — тесты spill-хранилища."""
import datetime
from pathlib import Path

import pytest

from multi_cli import store


class TestSanitizeId:
    def test_alnum_unchanged(self):
        assert store._sanitize_id("abc_123") == "abc_123"

    def test_special_replaced(self):
        assert store._sanitize_id("a/b:c") == "a_b_c"

    def test_empty(self):
        assert store._sanitize_id("") == "anon"

    def test_long_truncated(self):
        assert len(store._sanitize_id("A" * 100)) == 64


class TestRoot:
    def test_env_override(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
        assert store._root() == tmp_path

    def test_default_cwd(self, monkeypatch, tmp_path):
        monkeypatch.delenv("MULTI_CLI_RESULTS", raising=False)
        monkeypatch.chdir(tmp_path)
        assert store._root() == tmp_path / "cli-results"


class TestSpill:
    def test_str_content(self):
        meta = store.spill("id1", "stdout", "hello\nworld\n")
        assert meta["bytes"] == 12
        assert meta["lines"] == 2
        assert len(meta["sha256"]) == 64
        assert Path(meta["path"]).exists()
        assert Path(meta["path"]).read_text() == "hello\nworld\n"

    def test_bytes_content(self):
        meta = store.spill("id2", "stdout", b"\x00\x01")
        assert meta["bytes"] == 2
        assert meta["lines"] == 1

    def test_empty_content(self):
        meta = store.spill("id3", "stderr", "")
        assert meta["bytes"] == 0
        assert meta["lines"] == 0
        assert Path(meta["path"]).exists()

    def test_no_trailing_newline_one_line(self):
        meta = store.spill("id4", "stdout", "noline")
        assert meta["lines"] == 1

    def test_overwrite(self):
        store.spill("id5", "stdout", "first")
        meta = store.spill("id5", "stdout", "second")
        assert Path(meta["path"]).read_text() == "second"

    def test_path_in_day_dir(self):
        meta = store.spill("id6", "stdout", "x")
        today = datetime.date.today().isoformat()
        assert today in meta["path"]


class TestCleanup:
    def test_old_dir_removed(self, tmp_path, monkeypatch):
        root = tmp_path / "spill"
        old_date = (datetime.date.today() - datetime.timedelta(days=5)).isoformat()
        old_dir = root / old_date
        old_dir.mkdir(parents=True)
        (old_dir / "x.stdout").write_text("old")
        count = store.cleanup(1, root=root)
        assert count == 1
        assert not old_dir.exists()

    def test_today_kept(self, tmp_path):
        root = tmp_path / "spill"
        today = datetime.date.today().isoformat()
        d = root / today
        d.mkdir(parents=True)
        (d / "x").write_text("keep")
        count = store.cleanup(1, root=root)
        assert count == 0
        assert d.exists()

    def test_nonexistent_root(self, tmp_path):
        assert store.cleanup(1, root=tmp_path / "nope") == 0

    def test_non_date_dir_ignored(self, tmp_path):
        root = tmp_path / "spill"
        (root / "not-a-date").mkdir(parents=True)
        assert store.cleanup(1, root=root) == 0

    def test_file_entry_ignored(self, tmp_path):
        root = tmp_path / "spill"
        root.mkdir(parents=True)
        (root / "file.txt").write_text("x")
        assert store.cleanup(1, root=root) == 0


class TestResultPath:
    def test_preserves_extension(self):
        p = store.result_path("matches.jsonl")
        assert p.name == "matches.jsonl"
        today = datetime.date.today().isoformat()
        assert today in str(p)

    def test_no_extension(self):
        p = store.result_path("overflow")
        assert p.name == "overflow"

    def test_sanitizes(self):
        p = store.result_path("a/b.jsonl")
        assert "/" not in p.name

"""test_search.py — тесты multi-search модуля."""
import json
import os
import shutil
from pathlib import Path

import pytest

from multi_cli import search as search_mod
from multi_cli import EXIT_OK, EXIT_FAIL, EXIT_ARGS


def _parse_stdout(capsys):
    lines = capsys.readouterr().out.strip().split("\n")
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    meta = rows[-1]["_meta"]
    return rows[:-1], meta


class TestFindRg:
    def test_found(self):
        assert search_mod._find_rg() is True

    def test_not_found(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda x: None)
        assert search_mod._find_rg() is False


class TestRgRun:
    def test_basic(self, sample_tree):
        matches = search_mod._rg_run(
            str(sample_tree), ["order"], ["*.py"], 5, 0
        )
        assert len(matches) > 0
        assert all("file" in m and "line" in m and "match" in m for m in matches)

    def test_empty(self, sample_tree):
        matches = search_mod._rg_run(
            str(sample_tree), ["zzznomatch"], ["*.py"], 5, 0
        )
        assert matches == []

    def test_with_context(self, sample_tree):
        matches = search_mod._rg_run(
            str(sample_tree), ["order"], ["*.py"], 5, 2
        )
        assert len(matches) > 0

    def test_malformed_json_skipped(self, monkeypatch, sample_tree):
        class FakeProc:
            stdout = "\n{bad json\n" + json.dumps(
                {"type": "match", "data": {"path": {"text": "f"},
                 "line_number": 1, "lines": {"text": "order"}}}) + "\n"
            stderr = ""
            returncode = 0
        monkeypatch.setattr(search_mod.subprocess, "run",
                            lambda *a, **kw: FakeProc())
        matches = search_mod._rg_run(str(sample_tree), ["order"], ["*.py"], 5, 0)
        assert len(matches) == 1

    def test_non_match_event_skipped(self, monkeypatch, sample_tree):
        class FakeProc:
            stdout = (json.dumps({"type": "summary", "data": {}}) + "\n" +
                      json.dumps({"type": "match", "data": {
                          "path": {"text": "f"}, "line_number": 1,
                          "lines": {"text": "order"}}}) + "\n")
            stderr = ""
            returncode = 0
        monkeypatch.setattr(search_mod.subprocess, "run",
                            lambda *a, **kw: FakeProc())
        matches = search_mod._rg_run(str(sample_tree), ["order"], ["*.py"], 5, 0)
        assert len(matches) == 1


class TestGrepRun:
    def test_basic(self, sample_tree):
        matches = search_mod._grep_run(
            str(sample_tree), ["order"], ["*.py"]
        )
        assert len(matches) > 0

    def test_colon_in_path(self, tmp_path):
        d = tmp_path / "dir:with:colon"
        d.mkdir()
        (d / "f.txt").write_text("needle here\n", encoding="utf-8")
        matches = search_mod._grep_run(str(tmp_path), ["needle"], ["*.txt"])
        assert any("needle" in m["match"] for m in matches)

    def test_no_match(self, sample_tree):
        matches = search_mod._grep_run(
            str(sample_tree), ["zzznomatch"], ["*.py"]
        )
        assert matches == []

    def test_alternation_pattern(self, tmp_path):
        d = tmp_path / "alt"
        d.mkdir()
        (d / "f.txt").write_text("foo bar\nbaz qux\nnope\n", encoding="utf-8")
        matches = search_mod._grep_run(str(d), ["foo|baz"], ["*.txt"])
        assert len(matches) == 2
        texts = {m["match"] for m in matches}
        assert "foo bar" in texts
        assert "baz qux" in texts

    def test_multiple_patterns_or(self, tmp_path):
        d = tmp_path / "multi"
        d.mkdir()
        (d / "f.txt").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
        matches = search_mod._grep_run(str(d), ["alpha", "gamma"], ["*.txt"])
        assert len(matches) == 2

    def test_malformed_lines_skipped(self, monkeypatch, sample_tree):
        class FakeProc:
            stdout = "nocolon\nfile\x001:match\nonly\x00line\nfile\x00notanumber:text\nfile\x001:match\n"
            stderr = ""
            returncode = 0
        monkeypatch.setattr(search_mod.subprocess, "run",
                            lambda *a, **kw: FakeProc())
        matches = search_mod._grep_run(str(sample_tree), ["x"], ["*.py"])
        assert len(matches) == 2

    def test_empty_line_skipped(self, monkeypatch):
        class FakeProc:
            stdout = "\nfile\x001:match\n"
            stderr = ""
            returncode = 0
        monkeypatch.setattr(search_mod.subprocess, "run",
                            lambda *a, **kw: FakeProc())
        matches = search_mod._grep_run("/tmp", ["x"], ["*.py"])
        assert len(matches) == 1


class TestBuildTree:
    def test_groups_by_dir(self):
        matches = [
            {"file": "/root/lib/Order/A.py", "line": 1, "match": "x", "score": 2.0},
            {"file": "/root/lib/Order/A.py", "line": 2, "match": "y", "score": 1.0},
            {"file": "/root/lib/User/B.py", "line": 1, "match": "z"},
        ]
        tree, overflow = search_mod._build_tree(matches, "/root", 10)
        assert tree["total"] == 3
        assert tree["dirs"]["lib/Order"]["count"] == 2
        a_file = tree["dirs"]["lib/Order"]["files"]["/root/lib/Order/A.py"]
        assert a_file["count"] == 2
        assert a_file["best_score"] == 2.0
        b_file = tree["dirs"]["lib/User"]["files"]["/root/lib/User/B.py"]
        assert "best_score" not in b_file
        assert overflow == []

    def test_root_relative(self):
        matches = [{"file": "/root/a.py", "line": 1, "match": "x"}]
        tree, _ = search_mod._build_tree(matches, "/root", 10)
        assert tree["dirs"]["."]["count"] == 1

    def test_files_sorted_by_count(self):
        matches = [
            {"file": "/r/d/a.py", "line": 1, "match": "x"},
            {"file": "/r/d/b.py", "line": 1, "match": "x"},
            {"file": "/r/d/b.py", "line": 2, "match": "x"},
        ]
        tree, _ = search_mod._build_tree(matches, "/r", 10)
        names = list(tree["dirs"]["d"]["files"].keys())
        assert names[0] == "/r/d/b.py"

    def test_overflow_files(self):
        matches = [
            {"file": f"/r/d/f{i}.py", "line": 1, "match": "x"}
            for i in range(15)
        ]
        tree, overflow = search_mod._build_tree(matches, "/r", 10)
        d = tree["dirs"]["d"]
        assert len(d["files"]) == 10
        assert d["files_total"] == 15
        assert d["files_overflow"] == 5
        assert len(overflow) == 5

    def test_no_overflow(self):
        matches = [{"file": f"/r/d/f{i}.py", "line": 1, "match": "x"}
                   for i in range(3)]
        tree, overflow = search_mod._build_tree(matches, "/r", 10)
        assert "files_overflow" not in tree["dirs"]["d"]
        assert overflow == []

    def test_empty(self):
        tree, overflow = search_mod._build_tree([], "/r", 10)
        assert tree["total"] == 0
        assert tree["dirs"] == {}
        assert overflow == []


class TestWriteMatchesToFile:
    def test_writes_jsonl(self, tmp_path):
        shown = [{"file": "a", "line": 1, "match": "x"}]
        out = tmp_path / "sub" / "m.jsonl"
        meta = search_mod._write_matches_to_file(shown, str(out))
        assert meta["path"] == str(out.resolve())
        assert meta["lines"] == 1
        assert out.exists()
        assert json.loads(out.read_text())["file"] == "a"

    def test_empty_list(self, tmp_path):
        out = tmp_path / "empty.jsonl"
        meta = search_mod._write_matches_to_file([], str(out))
        assert meta["lines"] == 0
        assert out.read_text() == ""


class TestApplyLimits:
    def test_max_per_file(self):
        ranked = [
            {"file": "a", "line": i, "match": "x"} for i in range(10)
        ]
        shown, skipped = search_mod._apply_limits(ranked, 3, 100, 300)
        assert len(shown) == 3
        assert skipped == 7

    def test_max_total(self):
        ranked = [
            {"file": f"f{i}", "line": 1, "match": "x"} for i in range(10)
        ]
        shown, skipped = search_mod._apply_limits(ranked, 5, 4, 300)
        assert len(shown) == 4
        assert skipped == 6

    def test_truncate_match(self):
        ranked = [{"file": "a", "line": 1, "match": "A" * 100}]
        shown, _ = search_mod._apply_limits(ranked, 5, 100, 20)
        assert len(shown[0]["match"]) == 20

    def test_short_match_unchanged(self):
        ranked = [{"file": "a", "line": 1, "match": "short"}]
        shown, _ = search_mod._apply_limits(ranked, 5, 100, 300)
        assert shown[0]["match"] == "short"

    def test_empty(self):
        shown, skipped = search_mod._apply_limits([], 5, 100, 300)
        assert shown == []
        assert skipped == 0


class TestMain:
    def test_tree_default(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code in (EXIT_OK, EXIT_FAIL)
        assert rows == []
        assert "tree" in meta
        assert "matches_file" in meta
        assert "hint" in meta

    def test_tree_with_top_score(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert meta["rank"] == "bm25"
        assert "scores" in meta

    def test_flat_mode(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--flat",
        ])
        rows, meta = _parse_stdout(capsys)
        assert len(rows) > 0
        assert "matches_file" in meta
        assert "hint" in meta

    def test_flat_rank_none(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--rank", "none", "--flat",
        ])
        rows, meta = _parse_stdout(capsys)
        assert meta["rank"] == "none"
        assert all("score" not in r for r in rows)

    def test_flat_top_score(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--flat", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert "scores" in meta

    def test_tokenizer_code(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--tokenizer", "code", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert meta["rank"] == "bm25"

    def test_top_score_with_rank_none(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--rank", "none", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert "scores" not in meta

    def test_context_flag(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--context", "2",
        ])
        assert code in (EXIT_OK, EXIT_FAIL)

    def test_output_flag(self, capsys, sample_tree, tmp_path):
        out = tmp_path / "details.jsonl"
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py", "--output", str(out),
        ])
        rows, meta = _parse_stdout(capsys)
        assert meta["matches_file"]["path"] == str(out.resolve())
        assert out.exists()
        assert meta["matches_file"]["lines"] > 0

    def test_overflow_to_file(self, capsys, tmp_path):
        d = tmp_path / "big"
        d.mkdir()
        for i in range(15):
            (d / f"f{i}.py").write_text("order here\n", encoding="utf-8")
        code = search_mod.main([
            "--root", str(d), "--pattern", "order", "--include", "*.py",
        ])
        rows, meta = _parse_stdout(capsys)
        assert "overflow_file" in meta
        dir_entry = meta["tree"]["dirs"]["."]
        assert len(dir_entry["files"]) == 10
        assert dir_entry["files_overflow"] == 5

    def test_top_score_single_match(self, capsys, tmp_path):
        d = tmp_path / "single"
        d.mkdir()
        (d / "one.py").write_text("only order here\n", encoding="utf-8")
        code = search_mod.main([
            "--root", str(d), "--pattern", "order",
            "--include", "*.py", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert "scores" not in meta

    def test_no_matches(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "zzznomatch",
            "--include", "*.py",
        ])
        out = capsys.readouterr().out
        meta = json.loads(out.strip())
        assert code == 1
        assert meta["_meta"]["total"] == 0
        assert "hint" in meta["_meta"]

    def test_help(self, capsys):
        # H13: --help → exit 0, текст в stdout
        code = search_mod.main(["--help"])
        out = capsys.readouterr().out
        assert code == 0
        assert "Usage" in out

    def test_missing_root(self, capsys):
        code = search_mod.main(["--pattern", "x"])
        out = capsys.readouterr()
        assert code == 2
        assert "missing --root" in out.err
        obj = json.loads(out.out.strip())
        assert obj["hint"]

    def test_missing_pattern(self, capsys, sample_tree):
        code = search_mod.main(["--root", str(sample_tree)])
        out = capsys.readouterr()
        assert code == 2
        assert "missing --pattern" in out.err
        obj = json.loads(out.out.strip())
        assert obj["hint"]

    def test_root_not_found(self, capsys):
        code = search_mod.main([
            "--root", "/nonexistent/xyz", "--pattern", "x",
        ])
        out = capsys.readouterr()
        assert code == EXIT_ARGS
        assert "root not found" in out.err
        obj = json.loads(out.out.strip())
        assert "missing" in obj["hint"]

    def test_unknown_flag(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--bogus", "x",
        ])
        out = capsys.readouterr()
        assert code == EXIT_ARGS
        obj = json.loads(out.out.strip())
        assert "hint" in obj
        assert "--bogus" in obj["hint"]
        assert "--root" in obj["hint"]

    def test_grep_fallback(self, capsys, sample_tree, monkeypatch):
        monkeypatch.setattr(search_mod, "_find_rg", lambda: False)
        monkeypatch.setattr(shutil, "which",
                            lambda x: "/bin/grep" if x == "grep" else None)
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py",
        ])
        out = capsys.readouterr()
        assert "grep fallback" in out.err
        assert code in (EXIT_OK, EXIT_FAIL)

    def test_no_grep_no_rg(self, capsys, sample_tree, monkeypatch):
        monkeypatch.setattr(search_mod, "_find_rg", lambda: False)
        monkeypatch.setattr(shutil, "which", lambda x: None)
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py",
        ])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "neither rg nor grep" in err

    def test_repo_root_no_include(self, capsys, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        code = search_mod.main(["--root", ".", "--pattern", "x"])
        out = capsys.readouterr()
        assert code == EXIT_ARGS
        assert "repo root" in out.err
        assert json.loads(out.out.strip())["hint"]

    def test_bad_rank(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "x",
            "--include", "*.py", "--rank", "bogus",
        ])
        out = capsys.readouterr()
        assert code == EXIT_ARGS
        assert json.loads(out.out.strip())["hint"]

    def test_bad_tokenizer(self, capsys, sample_tree):
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "x",
            "--include", "*.py", "--tokenizer", "bogus",
        ])
        out = capsys.readouterr()
        assert code == EXIT_ARGS
        assert json.loads(out.out.strip())["hint"]

    def test_flat_top_score_single(self, capsys, tmp_path):
        d = tmp_path / "single"
        d.mkdir()
        (d / "one.py").write_text("only order here\n", encoding="utf-8")
        code = search_mod.main([
            "--root", str(d), "--pattern", "order",
            "--include", "*.py", "--flat", "--top-score",
        ])
        rows, meta = _parse_stdout(capsys)
        assert "scores" not in meta

    def test_flag_error_hint_unknown(self):
        assert search_mod._flag_error_hint("unknown flag: --x")

    def test_flag_error_hint_missing_value(self):
        assert search_mod._flag_error_hint("missing value for --root")

    def test_flag_error_hint_bad_int(self):
        assert search_mod._flag_error_hint("bad int for --context: x")

    def test_flag_error_hint_other(self):
        assert search_mod._flag_error_hint("random error") == ""

    def test_tree_no_info_tip(self, capsys, sample_tree, tmp_path, monkeypatch):
        import json as _json
        from multi_cli import hints
        h = tmp_path / "hints.json"
        h.write_text(_json.dumps({
            "search": {
                "hint_tree": "T {total}",
                "args": {},
            }
        }), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(h))
        hints.reset_cache()
        code = search_mod.main([
            "--root", str(sample_tree), "--pattern", "order",
            "--include", "*.py",
        ])
        rows, meta = _parse_stdout(capsys)
        assert meta["hint"] == f"T {meta['total']}"

    def test_main_entry(self, monkeypatch):
        called = []
        monkeypatch.setattr(search_mod, "main", lambda a: called.append(a))
        monkeypatch.setattr(search_mod.sys, "argv", ["multi-search"])
        with pytest.raises(SystemExit):
            search_mod.main_entry()
        assert called == [[]]


def test_build_tree_relevance_first_with_stable_ties_and_unscored_files():
    matches = [
        {'file':'/r/d/count', 'line':i, 'match':'needle', 'score':0.1}
        for i in range(1, 4)
    ] + [
        {'file':'/r/d/zbest', 'line':1, 'match':'needle', 'score':0.9},
        {'file':'/r/d/abest', 'line':1, 'match':'needle', 'score':0.9},
        {'file':'/r/d/unscored', 'line':1, 'match':'needle'},
    ]
    tree, overflow = search_mod._build_tree(matches, '/r', 2)
    entry = tree['dirs']['d']
    assert list(entry['files']) == ['/r/d/abest', '/r/d/zbest']
    assert entry['count'] == 6 and entry['files_total'] == 4 and entry['files_overflow'] == 2
    assert {m['file'] for m in overflow} == {'/r/d/count', '/r/d/unscored'}
    reversed_tree, _ = search_mod._build_tree(list(reversed(matches)), '/r', 2)
    assert tree == reversed_tree


def test_build_tree_score_uses_best_line_then_count_as_tiebreaker():
    matches = [
        {'file':'/r/a', 'line':1, 'match':'x', 'score':0.1},
        {'file':'/r/a', 'line':2, 'match':'x', 'score':0.8},
        {'file':'/r/b', 'line':1, 'match':'x', 'score':0.8},
        {'file':'/r/c', 'line':1, 'match':'x', 'score':0.4},
    ]
    tree, overflow = search_mod._build_tree(matches, '/r', 2)
    assert list(tree['dirs']['.']['files']) == ['/r/a', '/r/b']
    assert tree['dirs']['.']['files']['/r/a']['best_score'] == 0.8
    assert [m['file'] for m in overflow] == ['/r/c']


def test_rivals_clones_excluded_from_search(tmp_path):
    """references/rivals — локальные клоны конкурентов, поиск их не индексирует."""
    (tmp_path / "references" / "rivals" / "rtk").mkdir(parents=True)
    (tmp_path / "references" / "rivals" / "rtk" / "x.py").write_text("needle\n")
    (tmp_path / "references" / "rivals.md").write_text("needle\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "rivals.py").write_text("needle\n")
    matches = search_mod._grep_run(str(tmp_path), ["needle"], ["*.py", "*.md"])
    files = {m["file"].replace("\\", "/") for m in matches}
    assert not any("/references/rivals/" in f for f in files)
    assert any(f.endswith("references/rivals.md") for f in files)
    assert any(f.endswith("src/rivals.py") for f in files)
    assert "!**/references/rivals/**" in search_mod.EXCLUDE_GLOBS

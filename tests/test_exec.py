"""test_exec.py — тесты multi-exec модуля."""
import json
from pathlib import Path

import pytest

from multi_cli import exec as exec_mod
from multi_cli import EXIT_OK, EXIT_FAIL, EXIT_ARGS


def _parse_stdout(capsys):
    lines = capsys.readouterr().out.strip().split("\n")
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    meta = rows[-1]["_meta"]
    return rows[:-1], meta


class TestParseEntry:
    def test_basic(self):
        id_, spec = exec_mod._parse_entry("id=x :: echo hi")
        assert id_ == "x"
        assert spec == "echo hi"

    def test_no_match(self):
        assert exec_mod._parse_entry("no-sep") == (None, None)

    def test_empty(self):
        assert exec_mod._parse_entry("") == (None, None)

    def test_multiline_spec(self):
        id_, spec = exec_mod._parse_entry("id=x :: line1\nline2")
        assert id_ == "x"
        assert "line2" in spec


class TestParseRead:
    def test_path_only(self):
        assert exec_mod._parse_read("file.txt") == ("file.txt", 1, 100, False)

    def test_with_offset(self):
        assert exec_mod._parse_read("file.txt +445 25") == ("file.txt", 445, 25, False)

    def test_offset_only(self):
        assert exec_mod._parse_read("file.txt +10") == ("file.txt", 10, 100, False)

    def test_bad_offset(self):
        path, off, _, _ = exec_mod._parse_read("file.txt +abc")
        assert (path, off) == ("file.txt", 1)

    def test_bad_limit(self):
        path, _, lim, _ = exec_mod._parse_read("file.txt +1 xyz")
        assert (path, lim) == ("file.txt", 100)

    def test_empty(self):
        assert exec_mod._parse_read("") == ("", 1, 100, False)

    def test_zero_offset_clamped(self):
        _, off, _, _ = exec_mod._parse_read("file.txt +0 5")
        assert off == 1

    def test_zero_limit_clamped(self):
        _, _, lim, _ = exec_mod._parse_read("file.txt +1 0")
        assert lim == 1


class TestDetectStatus:
    def test_ok(self):
        assert exec_mod._detect_status(0, False) == "ok"

    def test_error(self):
        assert exec_mod._detect_status(1, False) == "error"

    def test_timeout(self):
        assert exec_mod._detect_status(124, True) == "timeout"

    def test_timeout_overrides_error(self):
        assert exec_mod._detect_status(1, True) == "timeout"


class TestRunCmd:
    def test_ok(self, tmp_path):
        row = exec_mod._run_cmd("t1", "echo hello", {"timeout": 10})
        assert row["status"] == "ok"
        assert row["exit"] == 0
        assert row["cmd"] == "echo hello"
        assert Path(row["stdout"]["path"]).read_text() == "hello\n"
        assert row["stdout"]["lines"] == 1
        assert "tail" not in row["stderr"]

    def test_error_with_tail(self):
        row = exec_mod._run_cmd(
            "t2", "echo E1>&2; echo E2>&2; exit 3", {"timeout": 10}
        )
        assert row["status"] == "error"
        assert "E2" in row["stderr"]["tail"]
        assert Path(row["stderr"]["path"]).read_text() == "E1\nE2\n"

    def test_tail_lines_error_config(self):
        row = exec_mod._run_cmd(
            "t3", "echo L1>&2; echo L2>&2; echo L3>&2; exit 1",
            {"timeout": 10, "tail_lines_error": 1, "truncate_line": 300},
        )
        assert "L3" in row["stderr"]["tail"]
        assert "L1" not in row["stderr"]["tail"]

    def test_tail_lines_ok_config(self):
        row = exec_mod._run_cmd(
            "t4", "echo O1; echo O2; echo O3; echo O4",
            {"timeout": 10, "tail_lines_ok": 1, "truncate_line": 300},
        )
        assert "O4" in row["stdout"]["tail"]

    def test_timeout(self):
        row = exec_mod._run_cmd(
            "t5", "sleep 100", {"timeout": 1}
        )
        assert row["status"] == "timeout"
        assert row["timeout"] is True

    def test_nul_bytes(self):
        row = exec_mod._run_cmd("t6", "printf 'a\\000b'", {"timeout": 10})
        assert Path(row["stdout"]["path"]).read_bytes() == b"a\x00b"

    def test_subprocess_exception(self, monkeypatch):
        def _boom(*a, **kw):
            raise OSError("boom")
        monkeypatch.setattr(exec_mod.subprocess, "Popen", _boom)
        row = exec_mod._run_cmd("t7", "echo x", {"timeout": 10})
        assert row["status"] == "error"
        assert "boom" in Path(row["stderr"]["path"]).read_text()


class TestRunRead:
    def test_ok(self, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\nl2\nl3\n", encoding="utf-8")
        row = exec_mod._run_read("r1", f"{f} +2 2", {})
        assert row["status"] == "ok"
        assert row["total_lines"] == 3
        assert row["offset"] == 2
        assert row["limit"] == 2
        assert row["eof"] is True
        assert Path(row["read"]["path"]).read_text() == "l2\nl3\n"

    def test_eof_full_read(self, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\n", encoding="utf-8")
        row = exec_mod._run_read("r2", f"{f} +1 100", {})
        assert row["eof"] is True
        assert "content_hash" in row

    def test_not_found(self):
        row = exec_mod._run_read("r3", "/nonexistent/file.txt +1 10", {})
        assert row["status"] == "error"
        assert row["error"] == "not found"

    def test_offset_beyond_eof(self, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\n", encoding="utf-8")
        row = exec_mod._run_read("r4", f"{f} +99 10", {})
        assert row["status"] == "error"
        assert row["error"] == "offset beyond EOF"
        assert row["total_lines"] == 1

    def test_read_permission_error(self, tmp_path):
        d = tmp_path / "adir"
        d.mkdir()
        row = exec_mod._run_read("r5", f"{d} +1 10", {})
        assert row["status"] == "error"
        assert row["error"] != "not found"

    def test_no_trailing_newline(self, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\nl2", encoding="utf-8")
        row = exec_mod._run_read("r6", f"{f} +1 10", {})
        assert row["eof"] is True
        assert "l2" in Path(row["read"]["path"]).read_text()

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.txt"
        f.write_text("", encoding="utf-8")
        row = exec_mod._run_read("r7", f"{f} +1 10", {})
        assert row["total_lines"] == 0
        assert row["eof"] is True


class TestLoadItems:
    def test_cmd_entries(self):
        items = exec_mod._load_items({
            "--input": "", "--cmd": ["id=a :: echo x"], "--read": [],
        })
        assert items == [("cmd", "a", "echo x")]

    def test_read_entries(self):
        items = exec_mod._load_items({
            "--input": "", "--cmd": [], "--read": ["id=b :: file.txt +1 5"],
        })
        assert items == [("read", "b", "file.txt +1 5")]

    def test_input_file(self, tmp_path):
        inp = tmp_path / "batch.json"
        inp.write_text(json.dumps([
            {"id": "r1", "file": "a.txt", "offset": 1, "limit": 5},
            {"id": "c1", "cmd": "echo hi"},
        ]), encoding="utf-8")
        items = exec_mod._load_items({
            "--input": str(inp), "--cmd": [], "--read": [],
        })
        assert ("read", "r1", "a.txt +1 5") in items
        assert ("cmd", "c1", "echo hi") in items

    def test_input_bad_json(self, tmp_path):
        inp = tmp_path / "bad.json"
        inp.write_text("{", encoding="utf-8")
        with pytest.raises(ValueError, match="bad input file"):
            exec_mod._load_items({
                "--input": str(inp), "--cmd": [], "--read": [],
            })

    def test_input_not_array(self, tmp_path):
        inp = tmp_path / "nd.json"
        inp.write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="JSON array"):
            exec_mod._load_items({
                "--input": str(inp), "--cmd": [], "--read": [],
            })

    def test_input_missing_id(self, tmp_path):
        inp = tmp_path / "ni.json"
        inp.write_text("[{'cmd': 'x'}]", encoding="utf-8")
        inp.write_text(json.dumps([{"cmd": "x"}]), encoding="utf-8")
        with pytest.raises(ValueError, match="need id"):
            exec_mod._load_items({
                "--input": str(inp), "--cmd": [], "--read": [],
            })

    def test_input_no_cmd_or_file(self, tmp_path):
        inp = tmp_path / "nc.json"
        inp.write_text(json.dumps([{"id": "x"}]), encoding="utf-8")
        with pytest.raises(ValueError, match="needs cmd or file"):
            exec_mod._load_items({
                "--input": str(inp), "--cmd": [], "--read": [],
            })


class TestRunParallel:
    def test_order_preserved(self):
        items = [
            ("cmd", "a", "echo a"),
            ("cmd", "b", "echo b"),
            ("cmd", "c", "echo c"),
        ]
        results = exec_mod._run_parallel(items, {"timeout": 10})
        assert [r["id"] for r in results] == ["a", "b", "c"]
        assert all(r["status"] == "ok" for r in results)

    def test_actual_parallel(self):
        import time
        items = [
            ("cmd", "a", "wc -l <(sleep 0.5; echo x)"),
            ("cmd", "b", "wc -l <(sleep 0.5; echo x)"),
            ("cmd", "c", "wc -l <(sleep 0.5; echo x)"),
        ]
        t0 = time.time()
        results = exec_mod._run_parallel(items, {"timeout": 10})
        elapsed = time.time() - t0
        assert len(results) == 3
        assert elapsed < 1.3  # параллельно ~0.5с, не ~1.5с

    def test_workers_config(self):
        items = [("cmd", str(i), "echo x") for i in range(5)]
        results = exec_mod._run_parallel(items, {"timeout": 10,
                                                 "parallel_workers": 2})
        assert len(results) == 5

    def test_read_items(self, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\nl2\n", encoding="utf-8")
        items = [
            ("read", "r1", f"{f} +1 10"),
            ("read", "r2", f"{f} +1 10"),
        ]
        results = exec_mod._run_parallel(items, {})
        assert all(r["status"] == "ok" for r in results)


class TestMain:
    def test_ok_cmd(self, capsys):
        code = exec_mod.main(["--row", "full", "--cmd", "id=a :: echo hi"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert meta["total"] == 1
        assert meta["failed"] == 0
        assert rows[0]["cmd"] == "echo hi"

    def test_error_cmd(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: exit 3"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[0]["status"] == "error"

    def test_help(self, capsys):
        # план/07 H13: --help → exit 0, текст в stdout
        code = exec_mod.main(["--help"])
        out = capsys.readouterr().out
        assert code == 0
        assert "Usage" in out

    def test_nothing_to_run(self, capsys):
        code = exec_mod.main([])
        err = capsys.readouterr().err
        assert code == 2
        assert "nothing to run" in err

    def test_bad_flag(self, capsys):
        code = exec_mod.main(["--bogus", "x"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "unknown flag" in err

    def test_bad_mode(self, capsys):
        code = exec_mod.main(["--mode", "bad", "--cmd", "id=a :: echo x"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS

    def test_parallel_denied(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel", "--cmd", "id=a :: rm -rf /tmp",
        ])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "parallel denied" in err

    def test_parallel_allowed(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel",
            "--cmd", "id=a :: ls /tmp",
        ])
        assert code in (EXIT_OK, EXIT_FAIL)

    def test_parallel_multi(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel",
            "--cmd", "id=a :: ls /tmp",
            "--cmd", "id=b :: ls /tmp",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code in (EXIT_OK, EXIT_FAIL)
        assert meta["total"] == 2
        assert [r["id"] for r in rows] == ["a", "b"]

    def test_duplicate_ids(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: echo x", "--cmd", "id=a :: echo y",
        ])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "duplicate" in err

    def test_empty_batch(self, capsys):
        code = exec_mod.main(["--cmd", "garbage-without-sep"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "bad --cmd entry" in err

    def test_timeout_flag_override(self, capsys):
        code = exec_mod.main([
            "--timeout", "1", "--cmd", "id=slow :: sleep 60",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[0]["status"] == "timeout"
        assert meta["timeout"] == 1

    def test_read_op(self, capsys, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("l1\nl2\n", encoding="utf-8")
        code = exec_mod.main(["--read", f"id=r :: {f} +1 10"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert rows[0]["total_lines"] == 2

    def test_input_file(self, capsys, tmp_path):
        inp = tmp_path / "b.json"
        inp.write_text(json.dumps([{"id": "x", "cmd": "echo hi"}]),
                       encoding="utf-8")
        code = exec_mod.main(["--input", str(inp)])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert rows[0]["id"] == "x"

    def test_dep_not_found(self, capsys, monkeypatch):
        monkeypatch.setattr(exec_mod.shutil, "which", lambda x: None)
        code = exec_mod.main(["--cmd", "id=a :: echo x"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "not found" in err

    def test_cleanup_exception_handled(self, capsys, monkeypatch):
        def _boom(*a, **kw):
            raise OSError("cleanup boom")
        monkeypatch.setattr(exec_mod.store, "cleanup", _boom)
        code = exec_mod.main(["--cmd", "id=a :: echo x"])
        assert code == EXIT_OK

    def test_bad_input_via_main(self, capsys, tmp_path):
        inp = tmp_path / "bad.json"
        inp.write_text("{bad", encoding="utf-8")
        code = exec_mod.main(["--input", str(inp)])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "bad input" in err
        # Подсказка обязана подставить {error} и сохранить {id,cmd} буквально:
        # незакэшированные фигурные скобки ломали str.format и оставляли {error}.
        assert "--input unreadable: bad input file" in err
        assert "JSON array of {id,cmd} or {id,file,offset,limit}" in err

    def test_bad_gate_flag_empty(self, capsys):
        """--require '' → ошибка про --require, а не про --input."""
        code = exec_mod.main(["--cmd", "id=a :: echo x", "--require", ""])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "--require needs ID=value, got: ''" in err
        assert "--input unreadable" not in err
        assert '--require "ID=DEP[,DEP]"' in err

    def test_read_without_id(self, capsys):
        code = exec_mod.main(["--read", "garbage-no-sep"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "bad --read entry" in err

    def test_main_entry(self, monkeypatch):
        called = []
        monkeypatch.setattr(exec_mod, "main", lambda a: called.append(a))
        monkeypatch.setattr(exec_mod.sys, "argv", ["multi-exec"])
        with pytest.raises(SystemExit):
            exec_mod.main_entry()
        assert called == [[]]

    def test_all_failed_hint(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: exit 1"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert "упали" in meta["hint"].lower() or "failed" in meta["hint"].lower() or meta["hint"]

    def test_partial_hint(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=ok :: echo hi",
            "--cmd", "id=bad :: exit 1",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert meta["hint"]

    def test_timeout_hint(self, capsys):
        code = exec_mod.main(["--timeout", "1", "--cmd", "id=slow :: sleep 60"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert "timeout" in meta["hint"].lower() or "2" in meta["hint"]

    def test_success_hint_has_tip(self, capsys):
        code = exec_mod.main(["--row", "full", "--cmd",
                              "id=a :: echo hi; exit 1"])
        rows, meta = _parse_stdout(capsys)
        assert "tail" in meta["hint"]

    def test_read_error_logged(self, capsys):
        code = exec_mod.main(["--read", "id=r :: /nonexistent/x.txt +1 10"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[0]["status"] == "error"

    def test_success_no_info_tip(self, capsys, tmp_path, monkeypatch):
        import json as _json
        from multi_cli import hints
        h = tmp_path / "hints.json"
        h.write_text(_json.dumps({
            "exec": {"hint_success": "OK {ok}/{total}", "args": {}},
        }), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(h))
        hints.reset_cache()
        code = exec_mod.main(["--row", "full", "--cmd", "id=a :: echo hi"])
        rows, meta = _parse_stdout(capsys)
        assert meta["hint"] == "OK 1/1"

    def test_failure_without_info_tip(self, capsys, tmp_path, monkeypatch):
        import json as _json
        from multi_cli import hints
        h = tmp_path / "hints.json"
        h.write_text(_json.dumps({
            "exec": {"hint_all_failed": "ALL {failed}/{total} FAILED", "args": {}},
        }), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_HINTS", str(h))
        hints.reset_cache()
        code = exec_mod.main(["--row", "full", "--cmd", "id=a :: exit 1"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert meta["hint"] == "ALL 1/1 FAILED"

    def test_success_hint(self, capsys):
        code = exec_mod.main(["--row", "full", "--cmd", "id=a :: echo hi"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert meta["hint"]

    def test_compact_drops_zero_counters_but_keeps_success_hint(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: echo hi"])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert meta["hint"] and "failed" not in meta
        assert "timeout" not in meta and "ms" not in meta

    def test_flag_error_hint_unknown(self):
        assert exec_mod._flag_error_hint("unknown flag: --x")

    def test_flag_error_hint_missing_value(self):
        assert exec_mod._flag_error_hint("missing value for --cmd")

    def test_flag_error_hint_bad_int(self):
        assert exec_mod._flag_error_hint("bad int for --timeout: x")

    def test_flag_error_hint_none(self):
        assert exec_mod._flag_error_hint("some other error") == ""


class TestGateHelpers:
    def test_add_require_dedupes(self):
        gates = {}
        exec_mod._add_require(gates, "b", ["a", "a", "c"])
        exec_mod._add_require(gates, "b", ["c", "d"])
        assert gates["require"]["b"] == ["a", "c", "d"]

    def test_add_expect_appends(self):
        gates = {}
        exec_mod._add_expect(gates, "a", "text", "x")
        exec_mod._add_expect(gates, "a", "regex", "y+")
        assert gates["expect"]["a"] == [("text", "x"), ("regex", "y+")]

    def test_parse_gate_entry_ok(self):
        assert exec_mod._parse_gate_entry("b=a", "--require") == ("b", "a")

    def test_parse_gate_entry_no_equals(self):
        with pytest.raises(ValueError, match="needs ID=value"):
            exec_mod._parse_gate_entry("b", "--require")

    def test_parse_gate_entry_empty_id(self):
        with pytest.raises(ValueError, match="nonempty"):
            exec_mod._parse_gate_entry("=a", "--require")

    def test_parse_gate_entry_empty_value(self):
        with pytest.raises(ValueError, match="nonempty"):
            exec_mod._parse_gate_entry("b=   ", "--require")

    def test_parse_gates(self):
        gates = {}
        exec_mod._parse_gates({
            "--require": ["b=a,c"],
            "--expect": ["a=hello"],
            "--expect-re": ["a=^he"],
        }, gates)
        assert gates["require"]["b"] == ["a", "c"]
        assert gates["expect"]["a"] == [("text", "hello"), ("regex", "^he")]

    def test_parse_gates_no_deps(self):
        with pytest.raises(ValueError, match="at least one dependency"):
            exec_mod._parse_gates({"--require": ["b=,"], "--expect": [],
                                   "--expect-re": []}, {})

    def test_parse_gates_bad_regex(self):
        with pytest.raises(ValueError, match="bad regex"):
            exec_mod._parse_gates({"--require": [], "--expect": [],
                                   "--expect-re": ["a=("]}, {})

    def test_validate_gates_ok(self):
        items = [("cmd", "a", "x"), ("cmd", "b", "y")]
        gates = {"require": {"b": ["a"]}, "expect": {"a": [("text", "x")]}}
        assert exec_mod._validate_gates(gates, items) is None

    def test_validate_gates_unknown_target(self):
        items = [("cmd", "a", "x")]
        assert "unknown id z" in exec_mod._validate_gates(
            {"require": {"z": ["a"]}}, items)

    def test_validate_gates_unknown_dep(self):
        items = [("cmd", "b", "x")]
        assert "unknown dependency a" in exec_mod._validate_gates(
            {"require": {"b": ["a"]}}, items)

    def test_validate_gates_self_dep(self):
        items = [("cmd", "b", "x")]
        assert "cannot depend on itself" in exec_mod._validate_gates(
            {"require": {"b": ["b"]}}, items)

    def test_validate_gates_wrong_order(self):
        items = [("cmd", "b", "x"), ("cmd", "a", "y")]
        assert "must appear before" in exec_mod._validate_gates(
            {"require": {"b": ["a"]}}, items)

    def test_validate_gates_unknown_expect(self):
        items = [("cmd", "a", "x")]
        assert "unknown id z" in exec_mod._validate_gates(
            {"expect": {"z": [("text", "x")]}}, items)


class TestRowText:
    def test_mixed_channels(self, tmp_path):
        out = tmp_path / "o.txt"
        out.write_text("hello\n", encoding="utf-8")
        empty = tmp_path / "e.txt"
        empty.write_text("", encoding="utf-8")
        sha = exec_mod.store.snapshot(b"snap\n")
        row = {
            "stdout": "not-a-dict",
            "stderr": {"path": str(empty)},
            "read": {"path": None, "sha256": sha, "dup_of": "prev"},
        }
        text = exec_mod._row_text(row)
        assert "snap" in text
        assert "hello" not in text

    def test_path_channel(self, tmp_path):
        out = tmp_path / "o.txt"
        out.write_text("hello\n", encoding="utf-8")
        assert exec_mod._row_text({"stdout": {"path": str(out)}}) == "hello\n"

    def test_broken_snapshot_is_skipped(self):
        row = {"read": {"path": None, "sha256": "zz", "dup_of": "prev"}}
        assert exec_mod._row_text(row) == ""

    def test_no_sha_is_skipped(self):
        assert exec_mod._row_text({"read": {"path": None}}) == ""


class TestApplyExpect:
    def test_no_checks(self):
        row = {"status": "ok"}
        exec_mod._apply_expect(row, None)
        assert row == {"status": "ok"}

    def test_not_ok_untouched(self):
        row = {"status": "error"}
        exec_mod._apply_expect(row, [("text", "x")])
        assert "expect_failed" not in row

    def test_text_and_regex_match(self, tmp_path):
        out = tmp_path / "o.txt"
        out.write_text("BUILD_OK\n", encoding="utf-8")
        row = {"status": "ok", "stdout": {"path": str(out)}}
        exec_mod._apply_expect(row, [("text", "BUILD_OK"), ("regex", r"^BUILD")])
        assert row["status"] == "ok"
        assert "expect_failed" not in row

    def test_failures(self, tmp_path):
        out = tmp_path / "o.txt"
        out.write_text("hello\n", encoding="utf-8")
        row = {"status": "ok", "stdout": {"path": str(out)}, "hint": "base"}
        exec_mod._apply_expect(row, [("text", "nope"), ("regex", "^zz")])
        assert row["status"] == "error"
        assert row["expect_failed"] == [
            {"kind": "text", "expr": "nope"},
            {"kind": "regex", "expr": "^zz"},
        ]
        assert row["hint"].startswith("base expected output not found")

    def test_failure_without_hint(self, tmp_path):
        out = tmp_path / "o.txt"
        out.write_text("hello\n", encoding="utf-8")
        row = {"status": "ok", "stdout": {"path": str(out)}}
        exec_mod._apply_expect(row, [("text", "nope")])
        assert row["hint"] == "expected output not found: text:nope"


class TestGatesMain:
    def test_require_runs_when_ok(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: echo x",
            "--cmd", "id=b :: echo y",
            "--require", "b=a",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert [r["status"] for r in rows] == ["ok", "ok"]
        assert "skipped" not in meta

    def test_require_skips_on_failure(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: exit 3",
            "--cmd", "id=b :: echo y",
            "--require", "b=a",
        ])
        rows, meta = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[1]["status"] == "skipped"
        assert rows[1]["skipped_by"] == ["a"]
        assert rows[1]["skipped_reason"] == "requirement"
        assert meta["skipped"] == 1

    def test_stop_on_error(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: exit 1",
            "--cmd", "id=b :: echo y",
            "--stop-on-error",
        ])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[1]["status"] == "skipped"
        assert rows[1]["skipped_reason"] == "stop_on_error"

    def test_expect_marks_error(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: echo hello",
            "--expect", "a=nope",
        ])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[0]["status"] == "error"
        assert rows[0]["expect_failed"] == [{"kind": "text", "expr": "nope"}]

    def test_expect_re_ok(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: echo hello",
            "--expect-re", "a=^hel",
        ])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert rows[0]["status"] == "ok"

    def test_expect_blocks_dependant(self, capsys):
        code = exec_mod.main([
            "--cmd", "id=a :: echo hello",
            "--cmd", "id=b :: echo y",
            "--expect", "a=nope",
            "--require", "b=a",
        ])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[1]["status"] == "skipped"

    def test_expect_in_parallel(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel",
            "--cmd", "id=a :: ls /tmp",
            "--expect", "a=definitely-not-there",
        ])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[0]["status"] == "error"

    def test_require_rejected_in_parallel(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel",
            "--cmd", "id=a :: ls /tmp",
            "--cmd", "id=b :: ls /tmp",
            "--require", "b=a",
        ])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "sequential" in err

    def test_stop_on_error_rejected_in_parallel(self, capsys):
        code = exec_mod.main([
            "--mode", "parallel", "--stop-on-error",
            "--cmd", "id=a :: ls /tmp",
        ])
        assert code == EXIT_ARGS

    def test_unknown_require_id(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: echo x", "--require", "a=zz"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "unknown dependency" in err

    def test_bad_gate_flag(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: echo x", "--require", "noequals"])
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "needs ID=value" in err

    def test_input_gates(self, capsys, tmp_path):
        inp = tmp_path / "g.json"
        inp.write_text(json.dumps([
            {"id": "a", "cmd": "echo BUILD_OK", "expect": "BUILD_OK",
             "expect_re": "^BUILD"},
            {"id": "b", "cmd": "echo after", "require": "a"},
        ]), encoding="utf-8")
        code = exec_mod.main(["--input", str(inp)])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert [r["status"] for r in rows] == ["ok", "ok"]

    def test_input_require_list_and_skip(self, capsys, tmp_path):
        inp = tmp_path / "g2.json"
        inp.write_text(json.dumps([
            {"id": "a", "cmd": "exit 1"},
            {"id": "b", "cmd": "echo after", "require": ["a"]},
        ]), encoding="utf-8")
        code = exec_mod.main(["--input", str(inp)])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_FAIL
        assert rows[1]["status"] == "skipped"

    def test_input_bad_require(self, tmp_path):
        inp = tmp_path / "g3.json"
        inp.write_text(json.dumps([{"id": "a", "cmd": "echo x", "require": [1]}]),
                       encoding="utf-8")
        with pytest.raises(ValueError, match="require must be a list"):
            exec_mod._load_items({"--input": str(inp), "--cmd": [], "--read": []})

    def test_input_bad_expect(self, tmp_path):
        inp = tmp_path / "g4.json"
        inp.write_text(json.dumps([{"id": "a", "cmd": "echo x", "expect": 5}]),
                       encoding="utf-8")
        with pytest.raises(ValueError, match="expect must be a nonempty string"):
            exec_mod._load_items({"--input": str(inp), "--cmd": [], "--read": []})

    def test_input_bad_expect_re(self, tmp_path):
        inp = tmp_path / "g5.json"
        inp.write_text(json.dumps([{"id": "a", "cmd": "echo x", "expect_re": "("}]),
                       encoding="utf-8")
        with pytest.raises(ValueError, match="expect_re bad regex"):
            exec_mod._load_items({"--input": str(inp), "--cmd": [], "--read": []})

    def test_input_expect_on_read(self, capsys, tmp_path):
        f = tmp_path / "f.txt"
        f.write_text("needle\n", encoding="utf-8")
        inp = tmp_path / "g6.json"
        inp.write_text(json.dumps([
            {"id": "r", "file": str(f), "offset": 1, "limit": 5, "expect": "needle"},
        ]), encoding="utf-8")
        code = exec_mod.main(["--input", str(inp)])
        rows, _ = _parse_stdout(capsys)
        assert code == EXIT_OK
        assert rows[0]["status"] == "ok"



def test_item_exception_isolated_sequential(monkeypatch, capsys):
    def boom(id_, spec, cfg):
        raise RuntimeError("spill boom")
    monkeypatch.setattr(exec_mod, "_run_cmd", boom)
    rc = exec_mod.main(["--cmd", "id=x :: echo hi", "--cmd", "id=y :: echo yo"])
    assert rc == 1
    rows, _meta = _parse_stdout(capsys)
    assert [r["id"] for r in rows] == ["x", "y"]
    assert all(r["status"] == "error" and "spill boom" in r["error"] for r in rows)
    assert all(r["hint"] for r in rows)


def test_parallel_item_exception_isolated(monkeypatch):
    def fake(id_, spec, cfg):
        if id_ == "bad":
            raise RuntimeError("parallel boom")
        return {"id": id_, "cmd": spec, "status": "ok", "exit": 0, "ms": 0}
    monkeypatch.setattr(exec_mod, "_run_cmd", fake)
    rows = exec_mod._run_parallel([("cmd", "ok1", "echo a"), ("cmd", "bad", "echo b")], {})
    assert [r["id"] for r in rows] == ["ok1", "bad"]
    assert rows[1]["status"] == "error" and "parallel boom" in rows[1]["error"]


def test_expand_sha_mismatch_fails(capsys):
    assert exec_mod.main(["--cmd", "id=sp1 :: echo hello"]) == 0
    capsys.readouterr()
    from multi_cli import store
    p = store.day_dir() / f"{store.storage_id('sp1')}.stdout"
    p.write_text("tampered\n", encoding="utf-8")
    assert exec_mod.main(["--expand", "sp1"]) == 2

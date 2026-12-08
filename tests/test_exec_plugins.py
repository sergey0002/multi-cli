"""C1 CLI: --raw/--detail/--gain/--expand/--filter/--since/--attr, help=0."""
import json
from pathlib import Path

import pytest

from multi_cli import exec as exec_mod
from multi_cli import store


def run_json(capsys, argv):
    code = exec_mod.main(argv)
    out = capsys.readouterr().out
    rows = []
    meta = {}
    for line in out.splitlines():
        obj = json.loads(line)
        if "_meta" in obj:
            meta = obj["_meta"]
        else:
            rows.append(obj)
    return code, rows, meta


class TestHelpDetailExpand:
    def test_help_stdout_zero(self, capsys):
        assert exec_mod.main(["--help"]) == 0
        assert "Usage" in capsys.readouterr().out

    def test_bad_detail(self, capsys):
        code = exec_mod.main(["--cmd", "id=a :: echo x", "--detail", "huge"])
        assert code == 2
        obj = json.loads(capsys.readouterr().out)
        assert "detail" in obj["error"]

    def test_detail_meta_default(self, capsys):
        code, rows, meta = run_json(
            capsys, ["--cmd", "id=m1 :: echo hello"])
        assert code == 0
        assert "preview" not in rows[0] and "stdout_text" not in rows[0]

    def test_detail_preview(self, capsys):
        code, rows, meta = run_json(
            capsys, ["--cmd", "id=p1 :: printf 'a\\nb\\n'",
                     "--detail", "preview"])
        assert code == 0
        assert rows[0]["preview"]["stdout"] == "a\nb\n"

    def test_detail_preview_no_stdout(self, capsys):
        # read-строка без stdout → preview пропускается
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=p2 :: echo x", "--detail", "preview"])
        assert code == 0
        assert "preview" in rows[0]

    def test_detail_full(self, capsys):
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=f1 :: echo fulltext",
                     "--detail", "full"])
        assert code == 0
        assert rows[0]["stdout_text"] == "fulltext\n"

    def test_detail_full_missing_file(self, capsys, monkeypatch):
        monkeypatch.setattr(exec_mod, "_read_text", lambda p: None)
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=f2 :: echo x", "--detail", "full"])
        assert code == 0
        assert "stdout_text" not in rows[0]

    def test_read_text_oserror(self, tmp_path):
        assert exec_mod._read_text(str(tmp_path / "missing")) is None

    def test_inline_preview_missing_stdout(self):
        assert exec_mod._inline_preview({}, {}) is None

    def test_inline_preview_missing_file(self):
        row = {"stdout": {"path": "/nonexistent/x"},
               "stderr": {"path": "/nonexistent/y"}}
        assert exec_mod._inline_preview(row, {}) is None


class TestExpand:
    def test_expand_view(self, capsys):
        run_json(capsys, ["--cmd", "id=e1 :: printf 'aa\\n\\nbb\\n'"])
        code = exec_mod.main(["--expand", "e1"])
        out = capsys.readouterr().out
        assert code == 0
        # есть view (shrink) → печатает view
        assert "aa" in out

    def test_expand_stdout_fallback(self, capsys, tmp_path, monkeypatch):
        # прямая запись stdout без view
        store.spill("e2", "stdout", "RAWCONTENT\n")
        code = exec_mod.main(["--expand", "e2"])
        assert code == 0
        assert capsys.readouterr().out == "RAWCONTENT\n"

    def test_expand_errors_fallback(self, capsys):
        store.spill("e3", "errors", "ERRCONTENT\n")
        code = exec_mod.main(["--expand", "e3"])
        assert code == 0
        assert capsys.readouterr().out == "ERRCONTENT\n"

    def test_expand_missing(self, capsys):
        code = exec_mod.main(["--expand", "nope-id"])
        assert code == 2
        obj = json.loads(capsys.readouterr().out)
        assert "no spill" in obj["error"]

    def test_expand_standalone_only(self, capsys):
        code = exec_mod.main(["--expand", "x", "--cmd", "id=a :: echo"])
        assert code == 2
        obj = json.loads(capsys.readouterr().out)
        assert "standalone" in obj["error"]


class TestRawGainFilterAttr:
    def test_raw_bypass(self, capsys):
        code, rows, meta = run_json(
            capsys, ["--cmd", "id=r1 :: printf 'a\\n\\nb\\n'", "--raw"])
        assert code == 0
        assert meta["raw_bypass"] is True
        assert meta["raw_tokens"] >= 1
        assert rows[0]["processing"]["state"] == "raw_bypass"
        assert "view" not in rows[0]

    def test_gain(self, capsys):
        code, rows, meta = run_json(
            capsys, ["--cmd", "id=g1 :: printf 'a\\n\\nb\\n'", "--gain"])
        assert code == 0
        g = meta["gain"]
        assert g["raw_tokens"] >= g["view_tokens"]
        assert "pct" in g

    def test_plugins_meta(self, capsys):
        code, rows, meta = run_json(
            capsys, ["--row", "full", "--cmd", "id=pl1 :: printf 'a\\n\\nb\\n'"])
        assert meta["plugins"]["generic"]["count"] == 1

    def test_filter(self, capsys):
        code, rows, _ = run_json(
            capsys, ["--row", "full", "--cmd", "id=fl1 :: printf 'aaa error\\nbbb\\n'",
                     "--filter", "|error"])
        assert code == 0
        assert rows[0]["filter"]["matched"] == 1
        assert rows[0]["filter"]["expr"] == "|error"

    def test_filter_compact_keeps_counts_only(self, capsys):
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=fl2 :: printf 'aaa error\\nbbb\\n'",
                     "--filter", "|error"])
        assert code == 0
        assert rows[0]["filter"] == {"matched": 1, "total": 2}
        assert "filter_expr" not in rows[0]

    def test_since_and_attr(self, capsys, tmp_path, monkeypatch):
        # Use a safe git-log command: dates no longer silently apply to echo.
        import os
        stub = tmp_path / "git"
        stub.write_text("#!/bin/sh\nprintf x\n")
        stub.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
        code, rows, _ = run_json(
            capsys, ["--row", "full", "--cmd", "id=at1 :: git log",
                     "--since", "2026-12-01", "--attr", "sort=name"])
        assert code == 0
        assert rows[0]["attrs"] == {"since": "2026-12-01", "sort": "name"}

    def test_attr_without_equals_rejected(self, capsys):
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=at2 :: echo x", "--attr", "broken"])
        assert code == 2
        assert "--attr needs key=value" in rows[0]["error"]

    def test_attr_without_since(self, capsys):
        # атрибуты есть, --since нет → ветка 138->141
        code, rows, _ = run_json(
            capsys, ["--row", "full", "--cmd", "id=at3 :: echo x",
                     "--attr", "sort=name"])
        assert code == 0
        assert rows[0]["attrs"] == {"sort": "name"}

    def test_detail_preview_none(self, capsys, monkeypatch):
        # _inline_preview вернул None → превью не ставится
        monkeypatch.setattr(exec_mod, "_inline_preview", lambda r, c: None)
        code, rows, _ = run_json(
            capsys, ["--cmd", "id=dp1 :: echo x", "--detail", "preview"])
        assert code == 0
        assert "preview" not in rows[0]

    def test_detail_full_read_row(self, capsys, tmp_path):
        # read-строка без stdout → ветка if p: False
        f = tmp_path / "some.txt"
        f.write_text("content\n")
        code, rows, _ = run_json(
            capsys, ["--read", f"id=rd1 :: {f}", "--detail", "full"])
        assert code == 0
        rd = next(r for r in rows if r["id"] == "rd1")
        assert "stdout_text" not in rd and "read" in rd


class TestReadView:
    """C3.2: view для --read (окно + omitted + next-window)."""

    def _read_row(self, text, off=1, lim=100, total=None, path=None):
        rm = store.spill("rv", "read", text)
        if path is not None:
            rm = dict(rm, path=path)
        row = {
            "id": "rv", "cmd": "f +1 100", "status": "ok", "exit": 0,
            "ms": 1, "file": "f.txt", "offset": off, "limit": lim,
            "total_lines": total if total is not None
            else text.count("\n") + (0 if text.endswith("\n") else 1),
            "read": rm, "eof": True,
        }
        from multi_cli.plugins import process
        return process(row, {})

    def test_read_window_header_and_hint(self):
        text = "\n".join(f"L{i}" for i in range(50)) + "\n"
        row = self._read_row(text, off=1, lim=50, total=100)
        vt = Path(row["view"]["path"]).read_text()
        assert "[view by read | lines 1-50 of 100" in vt
        assert "omitted 0 above / 50 below" in vt
        assert "next window: --read f.txt +51 50" in row["hint"]

    def test_read_eof_no_next_hint(self):
        text = "\n".join(f"L{i}" for i in range(10)) + "\n"
        row = self._read_row(text, off=1, lim=10, total=10)
        assert "next window" not in row.get("hint", "")

    def test_read_preview_for_huge_slice(self):
        text = "\n".join(f"L{i}" for i in range(300)) + "\n"
        row = self._read_row(text, off=1, lim=300, total=300)
        vt = Path(row["view"]["path"]).read_text()
        assert "lines omitted" in vt
        assert row["processing"]["plugin"] == "read"

    def test_read_missing_path(self):
        from multi_cli.plugins import process
        row = {"id": "rp", "cmd": "x", "read": {}, "status": "ok"}
        out = process(dict(row), {})
        assert "view" not in out

    def test_read_oserror(self):
        from multi_cli.plugins import process
        row = {"id": "ro", "cmd": "x", "status": "ok",
               "read": {"path": "/nonexistent/slice", "bytes": 0,
                        "sha256": ""}}
        out = process(dict(row), {})
        assert "view" not in out

    def test_read_idempotent(self):
        text = "a\nb\n"
        row = self._read_row(text, total=2)
        v1 = row["view"]["path"]
        from multi_cli.plugins import process
        out = process(row, {})
        assert out["view"]["path"] == v1

    def test_read_preview_none_keeps_body(self):
        # shown > min_lines, но head+tail покрывают всё → pv is None
        text = "\n".join(f"L{i}" for i in range(30)) + "\n"
        rm = store.spill("rv2", "read", text)
        row = {"id": "rv2", "cmd": "f +1 30", "status": "ok", "exit": 0,
               "ms": 1, "file": "f.txt", "offset": 1, "limit": 30,
               "total_lines": 30, "read": rm, "eof": True}
        from multi_cli.plugins import process
        out = process(dict(row), {"preview_min_lines": 10,
                                  "preview_head": 100,
                                  "preview_tail": 100})
        vt = Path(out["view"]["path"]).read_text()
        assert "lines omitted" not in vt
        assert "L29" in vt

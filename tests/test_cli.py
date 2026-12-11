"""test_cli.py — тесты парсера и JSON-Lines writer."""
import json

import pytest

from multi_cli import cli as cli_mod
from multi_cli import EXIT_OK, EXIT_FAIL, EXIT_ARGS


class TestParseArgv:
    def test_str_single(self):
        spec = {"--root": {"type": "str", "default": ""}}
        v, pos = cli_mod.parse_argv(["--root", "/x"], spec)
        assert v["--root"] == "/x"
        assert pos == []

    def test_int_value(self):
        spec = {"--n": {"type": "int", "default": 0}}
        v, _ = cli_mod.parse_argv(["--n", "42"], spec)
        assert v["--n"] == 42

    def test_int_bad(self):
        spec = {"--n": {"type": "int", "default": 0}}
        with pytest.raises(ValueError, match="bad int"):
            cli_mod.parse_argv(["--n", "abc"], spec)

    def test_multi_accumulate(self):
        spec = {"--p": {"type": "str", "multi": True}}
        v, _ = cli_mod.parse_argv(["--p", "a", "--p", "b"], spec)
        assert v["--p"] == ["a", "b"]

    def test_flag_bool(self):
        spec = {"--top": {"type": "flag"}}
        v, _ = cli_mod.parse_argv(["--top"], spec)
        assert v["--top"] is True

    def test_flag_default_false(self):
        spec = {"--top": {"type": "flag"}}
        v, _ = cli_mod.parse_argv([], spec)
        assert v["--top"] is False

    def test_missing_value(self):
        spec = {"--root": {"type": "str", "default": ""}}
        with pytest.raises(ValueError, match="missing value"):
            cli_mod.parse_argv(["--root"], spec)

    def test_unknown_flag(self):
        spec = {"--root": {"type": "str", "default": ""}}
        with pytest.raises(ValueError, match="unknown flag"):
            cli_mod.parse_argv(["--bogus", "x"], spec)

    def test_positional(self):
        spec = {"--root": {"type": "str", "default": ""}}
        v, pos = cli_mod.parse_argv(["free", "pos"], spec)
        assert pos == ["free", "pos"]

    def test_help(self):
        spec = {"--root": {"type": "str", "default": ""}}
        _, pos = cli_mod.parse_argv(["--help"], spec)
        assert pos == ["__help__"]


class TestEmitJsonl:
    def test_ok_no_failed(self, capsys):
        rows = [{"id": "a", "status": "ok"}]
        code = cli_mod.emit_jsonl(rows, {"failed": 0, "total": 1}, 100000)
        out = capsys.readouterr().out
        assert code == EXIT_OK
        assert '"status": "ok"' in out
        assert '"_meta"' in out

    def test_failed_exit_one(self, capsys):
        rows = [{"id": "a", "status": "error"}]
        code = cli_mod.emit_jsonl(rows, {"failed": 1, "total": 1}, 100000)
        assert code == EXIT_FAIL

    def test_empty_exit_two(self, capsys):
        code = cli_mod.emit_jsonl([], {"failed": 0}, 100000)
        assert code == EXIT_ARGS

    def test_truncation(self, capsys):
        rows = [{"id": str(i), "status": "ok"} for i in range(100)]
        code = cli_mod.emit_jsonl(rows, {"failed": 0, "total": 100}, 200)
        out = capsys.readouterr().out
        assert code == EXIT_OK
        lines = out.strip().split("\n")
        meta = json.loads(lines[-1])
        assert meta["_meta"]["truncated"] is True

    def test_meta_truncated_preserved(self, capsys):
        rows = [{"id": "a", "status": "ok"}]
        code = cli_mod.emit_jsonl(
            rows, {"failed": 0, "truncated": True}, 100000
        )
        out = capsys.readouterr().out
        meta = json.loads(out.strip().split("\n")[-1])
        assert meta["_meta"]["truncated"] is True


class TestTruncate:
    def test_short_no_cut(self):
        assert cli_mod.truncate("abc", 10) == "abc"

    def test_long_cut(self):
        result = cli_mod.truncate("A" * 100, 20)
        assert len(result) == 20
        assert result.endswith("...[cut]")

    def test_zero_limit(self):
        assert cli_mod.truncate("abc", 0) == ""


class TestTailLines:
    def test_last_n(self):
        text = "l1\nl2\nl3\nl4\nl5\n"
        result = cli_mod.tail_lines(text, 2, 300)
        assert "l4" in result
        assert "l5" in result
        assert "l1" not in result

    def test_zero_n(self):
        assert cli_mod.tail_lines("abc\n", 0, 300) == ""

    def test_empty_text(self):
        assert cli_mod.tail_lines("", 5, 300) == ""

    def test_no_trailing_newline(self):
        result = cli_mod.tail_lines("l1\nl2", 1, 300)
        assert result == "l2"

    def test_line_truncation(self):
        # план 19: лимит строки — в токенах, а не в символах.
        text = "A" * 100 + "\n"
        result = cli_mod.tail_lines(text, 1, 6)
        assert result.strip().endswith(cli_mod.CUT_MARKER)
        assert cli_mod.tokens.count(result) <= 6


class TestFail:
    def test_fail_message(self, capsys):
        code = cli_mod.fail("boom")
        err = capsys.readouterr().err
        assert code == EXIT_ARGS
        assert "boom" in err

    def test_fail_custom_code(self):
        code = cli_mod.fail("x", code=1)
        assert code == 1


def test_budget_footer_second_fallback_keeps_failed_and_omitted(capsys):
    rows = [{"id": "a"}]
    rc = cli_mod.emit_budget_jsonl(rows, {"failed": 2, "hint": "x" * 500, "total": 1}, 150)
    assert rc == 1
    parsed = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    meta = parsed[-1]["_meta"]
    assert meta["failed"] == 2 and meta["omitted"] == 0


def test_budget_compact_row_preview(capsys):
    rows = [{"id": "big", "status": "ok", "exit": 0,
             "stdout_text": "BEGIN" + "x" * 1000 + "END"}]
    rc = cli_mod.emit_budget_jsonl(rows, {"total": 1}, 400)
    assert rc == 0
    out = capsys.readouterr().out
    assert "BEGIN" in out and "END" in out

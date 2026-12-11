"""test_rowview.py — signal-only проекция row/_meta (compact v3 по умолчанию)."""
import io
import json

import pytest

from multi_cli import exec as exec_mod
from multi_cli import rowview
from multi_cli.plugins import _metrics


def _parse_stdout(capsys):
    lines = capsys.readouterr().out.strip().split("\n")
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    return rows[:-1], rows[-1]["_meta"]


def _row(tmp_path, **over):
    """Полный внутренний row с реальными spill-файлами."""
    out = tmp_path / "a.stdout"
    out.write_text("hi\n", encoding="utf-8")
    err = tmp_path / "a.stderr"
    err.write_text("", encoding="utf-8")
    view = tmp_path / "a.view"
    view.write_text("hi\n", encoding="utf-8")
    row = {
        "id": "a",
        "cmd": "echo hi",
        "cmd_executed": "echo hi",
        "status": "ok",
        "exit": 0,
        "ms": 5,
        "file": str(tmp_path / "src.txt"),
        "offset": 1,
        "limit": 100,
        "stdout": {"path": str(out), "bytes": 3, "lines": 1, "sha256": "abc"},
        "stderr": {"path": str(err), "bytes": 0, "lines": 0, "sha256": "def"},
        "timeout": False,
        "content_hash": "sha256:abc",
        "_explicit_view": True,
        "filter_expr": "|KEEP",
        "attrs": {"treegroup.1": "x"},
        "filter": {"expr": "|KEEP", "matched": 1, "total": 2},
        "processing": {"plugin": "generic", "applied": ["ratio_gate"],
                       "defaults_used": False, "ratio": 1.0, "state": "applied"},
        "view": {"path": str(view), "bytes": 3, "lines": 1, "sha256": "ghi",
                 "based_on": "abc", "plugin": "generic", "format": "lines",
                 "applied": ["ansi_strip"]},
        "errors": {"count": 0, "file": str(tmp_path / "a.errors")},
    }
    row.update(over)
    return row


META = {
    "total": 1,
    "failed": 0,
    "timeout": 0,
    "ms": 12,
    "truncated": False,
    "raw_tokens": 0,
    "schema": 3,
    "hint": "ok 1/1",
    "plugins": {"generic": {"count": 1, "tokens_est": 10, "tokens_saved": 3}},
}


def test_default_drops_service_and_echo_fields(tmp_path):
    out = rowview.project_row(_row(tmp_path), {})
    for key in ("content_hash", "_explicit_view", "filter_expr", "attrs",
                "file", "offset", "limit", "ms", "exit", "timeout",
                "cmd_executed"):
        assert key not in out
    assert out["filter"] == {"matched": 1, "total": 2}
    assert "processing" not in out
    assert "errors" not in out
    assert "sha256" not in out["stdout"]


def test_request_echo_and_state_can_be_kept(tmp_path):
    cfg = {"row": {"keep": ["attrs", "processing.plugin", "filter.expr"]}}
    out = rowview.project_row(_row(tmp_path), cfg)
    assert out["attrs"] == {"treegroup.1": "x"}
    assert out["processing"] == {"plugin": "generic"}
    assert out["filter"]["expr"] == "|KEEP"


def test_inline_channel_has_no_bytes_and_view_dup_is_dropped(tmp_path):
    out = rowview.project_row(_row(tmp_path), {})
    assert out["stdout"] == {"text": "hi\n"}
    assert "view" not in out


def test_bytes_with_text_can_be_enabled(tmp_path):
    out = rowview.project_row(_row(tmp_path), {"row": {"bytes_with_text": True}})
    assert out["stdout"] == {"text": "hi\n", "bytes": 3}


def test_empty_channel_is_omitted_and_tail_kept(tmp_path):
    out = rowview.project_row(_row(tmp_path), {})
    assert "stderr" not in out
    row = _row(tmp_path)
    row["stderr"]["tail"] = "boom"
    out = rowview.project_row(row, {})
    assert out["stderr"] == {"tail": "boom", "path": "a.stderr"} or \
        out["stderr"]["tail"] == "boom"


def test_line_counts_hidden_but_range_kept(tmp_path):
    out = rowview.project_row(_row(tmp_path), {"row": {"inline_max_bytes": 0}})
    assert "lines" not in out["stdout"]
    kept = rowview.project_row(_row(tmp_path), {
        "row": {"inline_max_bytes": 0, "keep_line_counts": True}})
    assert kept["stdout"]["lines"] == 1


def test_dup_channel_is_minimal(tmp_path):
    row = _row(tmp_path)
    row["read"] = {"dup_of": "other", "sha256": "s", "bytes": 10,
                   "lines": [1, 5], "path": None}
    assert rowview.project_row(row, {})["read"] == {"dup_of": "other",
                                                   "lines": [1, 5]}
    row["read"] = {"dup_of": "other", "bytes": 10, "lines": 3, "path": None}
    assert rowview.project_row(row, {})["read"] == {"dup_of": "other"}
    full = rowview.project_row(row, {"row": {"dup_channels_minimal": False}})
    assert full["read"]["bytes"] == 10


def test_errors_only_when_found(tmp_path):
    row = _row(tmp_path)
    row["errors"] = {"count": 2, "file": str(tmp_path / "a.errors")}
    out = rowview.project_row(row, {})
    assert out["errors"] == {"count": 2, "file": "a.errors"}
    assert "errors" in rowview.project_row(
        _row(tmp_path), {"row": {"errors_only_when_found": False}})


def test_row_hint_only_on_failure(tmp_path):
    ok = rowview.project_row(_row(tmp_path, hint="tip"), {})
    assert ok["hint"] == "tip"
    failed = rowview.project_row(
        _row(tmp_path, hint="tip", status="error", exit=2), {})
    assert failed["hint"] == "tip"
    hidden = rowview.project_row(
        _row(tmp_path, hint="tip"), {"row": {"row_hint_only_on_failure": True}})
    assert "hint" not in hidden


def test_dedup_hint_survives_on_ok_row(tmp_path):
    row = _row(tmp_path, hint="same output as id=other")
    row["stdout"] = {"dup_of": "other", "bytes": 3, "path": None}
    assert rowview.project_row(row, {})["hint"] == "same output as id=other"


def test_non_zero_exit_and_true_timeout_are_kept(tmp_path):
    row = _row(tmp_path, status="error", exit=2, timeout=True)
    row["cmd_executed"] = "echo hi --color"
    out = rowview.project_row(row, {})
    assert out["exit"] == 2 and out["timeout"] is True
    assert out["cmd_executed"] == "echo hi --color"


def test_explicit_flags_can_restore_defaults(tmp_path):
    cfg = {"row": {"ms_threshold_ms": 0, "cmd_executed_when_differs": False,
                   "timeout_only_when_true": False,
                   "exit_only_when_nonzero": False}}
    out = rowview.project_row(_row(tmp_path), cfg)
    assert out["ms"] == 5 and out["cmd_executed"] == "echo hi"
    assert out["timeout"] is False and out["exit"] == 0


def test_ms_published_only_above_threshold(tmp_path):
    assert "ms" not in rowview.project_row(_row(tmp_path), {})
    slow = rowview.project_row(_row(tmp_path, ms=2500), {})
    assert slow["ms"] == 2500
    assert rowview.project_row(_row(tmp_path, ms=2500),
                               {"row": {"ms_threshold_ms": 5000}}) == \
        rowview.project_row(_row(tmp_path), {"row": {"ms_threshold_ms": 5000}})
    assert "ms" not in rowview.project_row(
        _row(tmp_path), {"row": {"ms_threshold_ms": 10}})


def test_meta_ms_published_only_above_threshold():
    assert "ms" not in rowview.project_meta(dict(META, ms=12), {})
    assert rowview.project_meta(dict(META, ms=1500), {})["ms"] == 1500
    assert rowview.project_meta(META, {"row": {"ms_threshold_ms": 0}})["ms"] == 12


def test_state_is_kept_unless_default(tmp_path):
    for state in ("raw_bypass", "skipped_protected", "failed_fail_open",
                  "skipped_duplicate", "skipped_mtime", "binary_metadata"):
        row = _row(tmp_path)
        row["processing"]["state"] = state
        assert rowview.project_row(row, {})["processing"]["state"] == state
    for state in ("applied", "skipped_not_smaller"):
        row = _row(tmp_path)
        row["processing"]["state"] = state
        assert "processing" not in rowview.project_row(row, {})


def test_input_row_is_not_mutated(tmp_path):
    row = _row(tmp_path)
    before = json.dumps(row, sort_keys=True)
    rowview.project_row(row, {})
    assert json.dumps(row, sort_keys=True) == before


def test_relative_paths_and_hint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    row = _row(tmp_path, status="error", exit=2,
               hint=f"captured stderr: {tmp_path / 'a.stderr'}")
    row["groups"] = {"path": str(tmp_path / "a.groups"), "bytes": 1, "lines": 1}
    out = rowview.project_row(row, {"row": {"inline_max_bytes": 0}})
    assert out["stdout"]["path"] == "a.stdout"
    assert out["view"]["path"] == "a.view"
    assert out["groups"]["path"] == "a.groups"
    assert out["hint"] == "captured stderr: a.stderr"


def test_absolute_paths_can_be_kept(tmp_path):
    cfg = {"row": {"relative_paths": False, "inline_max_bytes": 0}}
    out = rowview.project_row(_row(tmp_path), cfg)
    assert out["stdout"]["path"].startswith("/")


def test_paths_outside_cwd_stay_absolute(tmp_path, monkeypatch):
    sub = tmp_path / "sub"
    sub.mkdir()
    monkeypatch.chdir(sub)
    out = rowview.project_row(_row(tmp_path), {"row": {"inline_max_bytes": 0}})
    assert out["stdout"]["path"].startswith("/")


def test_relative_path_handles_non_string():
    assert rowview.relative_path(None) is None
    assert rowview.relative_path("") == ""
    assert rowview.relativize_text(None) is None
    assert rowview.relativize_text("no path") == "no path"


def test_inline_respects_limit_and_guards(tmp_path):
    big = tmp_path / "big.stdout"
    big.write_text("x" * 500, encoding="utf-8")
    row = _row(tmp_path)
    row["stdout"] = {"path": str(big), "bytes": 500, "lines": 1, "sha256": "s"}
    assert "path" in rowview.project_row(row, {})["stdout"]

    binary = tmp_path / "bin.stdout"
    binary.write_bytes(b"\x00\x01")
    row["stdout"] = {"path": str(binary), "bytes": 2, "lines": 1, "sha256": "s"}
    assert "path" in rowview.project_row(row, {})["stdout"]

    latin = tmp_path / "latin.stdout"
    latin.write_bytes(b"\xff\xfe")
    row["stdout"] = {"path": str(latin), "bytes": 2, "lines": 1, "sha256": "s"}
    assert "path" in rowview.project_row(row, {})["stdout"]

    secret = tmp_path / "secret.stdout"
    secret.write_text("api_key = SECRET123456789\n", encoding="utf-8")
    row["stdout"] = {"path": str(secret), "bytes": 26, "lines": 1, "sha256": "s"}
    assert "path" in rowview.project_row(row, {})["stdout"]

    missing = tmp_path / "gone.stdout"
    row["stdout"] = {"path": str(missing), "bytes": 3, "lines": 1, "sha256": "s"}
    assert "path" in rowview.project_row(row, {})["stdout"]

    row["stdout"] = {"path": None, "bytes": 3, "lines": 1, "sha256": "s"}
    assert rowview.project_row(row, {})["stdout"]["path"] is None


def test_inline_disabled_for_protected_source_error_and_detail(tmp_path):
    for over in ({"processing": {"plugin": "x", "state": "skipped_protected"}},
                 {"source_error": "changed"}):
        out = rowview.project_row(_row(tmp_path, **over), {})
        assert "path" in out["stdout"]
    out = rowview.project_row(_row(tmp_path), {"_detail": "full"})
    assert "path" in out["stdout"]
    out = rowview.project_row(_row(tmp_path), {
        "_detail": "full", "row": {"inline_only_when_detail_meta": False}})
    assert "text" in out["stdout"]


def test_inline_can_be_disabled(tmp_path):
    out = rowview.project_row(_row(tmp_path), {"row": {"inline_max_bytes": 0}})
    assert "path" in out["stdout"]


def test_view_inlined_when_differs_from_stdout(tmp_path):
    row = _row(tmp_path)
    row["view"]["path"] = str(tmp_path / "b.view")
    (tmp_path / "b.view").write_text("HI\n", encoding="utf-8")
    assert rowview.project_row(row, {})["view"] == {"text": "HI\n"}
    assert rowview.project_row(row, {"row": {"bytes_with_text": True}})["view"] == {
        "text": "HI\n", "bytes": 3}


def test_errors_without_file_field(tmp_path):
    row = _row(tmp_path)
    row["errors"] = {"count": 1}
    assert rowview.project_row(row, {})["errors"] == {"count": 1}
    row["errors"] = {"count": 1, "file": str(tmp_path / "a.errors")}
    out = rowview.project_row(row, {"row": {"relative_paths": False}})
    assert out["errors"]["file"].startswith("/")


def test_view_without_readable_file_is_not_inlined(tmp_path):
    row = _row(tmp_path)
    row["view"]["path"] = str(tmp_path / "missing.view")
    out = rowview.project_row(row, {})
    assert out["view"]["path"].endswith("missing.view")


def test_empty_text_blocks_are_dropped(tmp_path):
    row = _row(tmp_path, stdout_text="", preview={})
    row["stderr_text"] = "boom"
    out = rowview.project_row(row, {"row": {"inline_max_bytes": 0}})
    assert "stdout_text" not in out and "preview" not in out
    assert out["stderr_text"] == "boom"


def test_meta_drops_zero_and_default_fields():
    out = rowview.project_meta(META, {})
    assert out == {"total": 1, "hint": "ok 1/1"}
    assert rowview.project_meta(META, {"row": {"keep": ["_meta.plugins"]}}) == {
        "total": 1,
        "hint": "ok 1/1",
        "plugins": {"generic": {"count": 1, "tokens_est": 10, "tokens_saved": 3}},
    }


def test_meta_keeps_failures_and_relativizes_hint(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    meta = dict(META, failed=2, timeout=1, truncated=True, raw_tokens=7,
                hint=f"see {tmp_path}/x.stderr")
    out = rowview.project_meta(meta, {})
    assert out["failed"] == 2 and out["timeout"] == 1
    assert out["truncated"] is True and out["raw_tokens"] == 7
    assert out["hint"] == "see x.stderr"


def test_meta_defaults_can_be_kept():
    cfg = {"row": {"success_hint": False, "ms_threshold_ms": 0,
                   "meta_only_nonzero": False,
                   "truncated_only_when_true": False,
                   "raw_tokens_only_when_nonzero": False}}
    out = rowview.project_meta(META, cfg)
    assert "hint" not in out and out["ms"] == 12
    assert out["failed"] == 0 and out["timeout"] == 0
    assert out["truncated"] is False and out["raw_tokens"] == 0


def test_meta_hint_published_on_success():
    assert rowview.project_meta(dict(META, failed=0), {})["hint"] == "ok 1/1"


def test_meta_hint_non_string_is_untouched():
    meta = dict(META, failed=1, hint={"a": 1})
    assert rowview.project_meta(meta, {})["hint"] == {"a": 1}


def test_schema_version():
    assert rowview.schema_version({}) == 3
    assert rowview.schema_version({"row": {"schema": 4}}) == 4


def test_compact_false_returns_input(tmp_path):
    row = _row(tmp_path)
    assert rowview.project_row(row, {"row": {"compact": False}}) is row
    assert rowview.project_meta(META, {"row": {"compact": False}}) is META


def test_row_mode_overrides_config():
    assert rowview.compact_enabled({"row": {"compact": True}, "_row": "full"}) is False
    assert rowview.compact_enabled({"row": {"compact": False}, "_row": "compact"}) is True


def test_env_overrides_config(monkeypatch):
    monkeypatch.setenv("MULTI_CLI_ROW", "full")
    assert rowview.compact_enabled({"row": {"compact": True}}) is False
    monkeypatch.setenv("MULTI_CLI_ROW", "compact")
    assert rowview.compact_enabled({"row": {"compact": False}}) is True


def test_keep_restores_dropped_path(tmp_path):
    cfg = {"row": {"compact": True, "keep": ["stdout.sha256"],
                   "inline_max_bytes": 0}}
    assert rowview.project_row(_row(tmp_path), cfg)["stdout"]["sha256"] == "abc"


def test_custom_drop_list_replaces_default(tmp_path):
    cfg = {"row": {"compact": True, "drop": ["processing.plugin"],
                   "inline_max_bytes": 0}}
    out = rowview.project_row(_row(tmp_path), cfg)
    assert "plugin" not in out["processing"]
    assert out["stdout"]["sha256"] == "abc"


def test_wildcard_and_nested_paths():
    row = {"groups": {"a": {"sha256": "x", "bytes": 1}}}
    cfg = {"row": {"compact": True, "drop": ["groups.*.sha256"]}}
    assert rowview.project_row(row, cfg) == {"groups": {"a": {"bytes": 1}}}


def test_non_dict_channel_and_list_values(tmp_path):
    row = _row(tmp_path)
    row["stdout"] = "not a dict"
    row["tags"] = [{"sha256": "x"}]
    cfg = {"row": {"compact": True, "drop": ["tags.*.sha256"]}}
    out = rowview.project_row(row, cfg)
    assert out["stdout"] == "not a dict"
    assert out["tags"] == [{}]


@pytest.mark.parametrize("cfg,message", [
    ({"row": []}, "row must be an object"),
    ({"row": {"compact": "yes"}}, "row.compact must be a boolean"),
    ({"row": {"relative_paths": 1}}, "row.relative_paths must be a boolean"),
    ({"row": {"ms_threshold_ms": -1}},
     "row.ms_threshold_ms must be a nonnegative integer"),
    ({"row": {"ms_threshold_ms": "10"}},
     "row.ms_threshold_ms must be a nonnegative integer"),
    ({"row": {"drop": "sha256"}}, "row.drop must be an array of nonempty strings"),
    ({"row": {"keep": [1]}}, "row.keep must be an array of nonempty strings"),
    ({"row": {"inline_max_bytes": -1}},
     "row.inline_max_bytes must be a nonnegative integer"),
    ({"row": {"inline_max_bytes": "10"}},
     "row.inline_max_bytes must be a nonnegative integer"),
    ({"row": {"schema": "3"}}, "row.schema must be an integer"),
])
def test_validate_rejects_bad_config(cfg, message):
    assert rowview.validate(cfg) == message


def test_validate_accepts_absent_and_valid():
    assert rowview.validate({}) is None
    assert rowview.validate({"row": {"compact": False, "drop": [], "keep": [],
                                     "inline_max_bytes": 0, "schema": 3}}) is None


def test_cli_compact_by_default(capsys):
    assert exec_mod.main(["--cmd", "id=a :: echo hi"]) == 0
    rows, meta = _parse_stdout(capsys)
    assert rows[0]["stdout"] == {"text": "hi\n", "bytes": 3}
    assert set(rows[0]) == {"id", "cmd", "status", "stdout", "processing"}
    assert rows[0]["processing"] == {"state": "passthrough_inline"}
    assert set(meta) == {"total", "hint"}


def test_cli_row_full_keeps_everything(capsys):
    assert exec_mod.main(["--row", "full", "--cmd", "id=a :: echo hi"]) == 0
    rows, meta = _parse_stdout(capsys)
    assert rows[0]["stdout"]["sha256"]
    assert rows[0]["processing"]["ratio"] == 1.0
    assert rows[0]["processing"]["applied"] == ["ratio_gate"]
    assert meta["plugins"]["generic"]["tokens_est"] == 0
    assert meta["failed"] == 0 and meta["hint"] and meta["schema"] == 3


def test_cli_rejects_bad_row_mode(capsys):
    assert exec_mod.main(["--row", "weird", "--cmd", "id=a :: echo hi"]) == 2
    assert "bad --row" in capsys.readouterr().err


def test_cli_rejects_bad_row_config(capsys, cfg_factory):
    cfg_factory({"row": {"compact": "yes"}})
    assert exec_mod.main(["--cmd", "id=a :: echo hi"]) == 2
    assert "row.compact must be a boolean" in capsys.readouterr().err


def test_cli_error_row_keeps_hint_exit_and_errors(capsys):
    assert exec_mod.main(["--cmd", "id=a :: ls /nonexistent"]) == 1
    rows, meta = _parse_stdout(capsys)
    assert rows[0]["exit"] == 2 and rows[0]["status"] == "error"
    assert rows[0]["hint"]
    assert meta["failed"] == 1 and meta["hint"]


def test_cli_detail_full_does_not_inline(capsys):
    assert exec_mod.main(["--detail", "full", "--cmd", "id=a :: echo hi"]) == 0
    rows, _ = _parse_stdout(capsys)
    assert rows[0]["stdout"]["path"]
    assert rows[0]["stdout_text"] == "hi\n"
    assert "stderr_text" not in rows[0]


def test_cli_gain_reports_emitted_and_net(capsys):
    assert exec_mod.main(["--gain", "--cmd", "id=a :: echo hi"]) == 0
    _, meta = _parse_stdout(capsys)
    gain = meta["gain"]
    assert gain["baseline_tokens"] == _metrics.tokens_count("hi\n")
    assert gain["emitted_tokens"] > 0
    assert gain["net_saved"] == gain["baseline_tokens"] - gain["emitted_tokens"]


def test_cli_expand_works_after_inline_output(capsys):
    assert exec_mod.main(["--cmd", "id=rv :: echo hi"]) == 0
    rows, _ = _parse_stdout(capsys)
    assert rows[0]["stdout"] == {"text": "hi\n", "bytes": 3}
    assert exec_mod.main(["--expand", "rv", "--text"]) == 0
    assert capsys.readouterr().out.strip() == "hi"


def test_cli_row_config_change_does_not_break_dedup(capsys, cfg_factory):
    cfg_factory({"row": {"inline_max_bytes": 0}})
    assert exec_mod.main(["--cmd", "id=d1 :: printf 'same\\n'"]) == 0
    capsys.readouterr()
    cfg_factory({"row": {"inline_max_bytes": 200}})
    assert exec_mod.main(["--cmd", "id=d2 :: printf 'same\\n'"]) == 0
    rows, _ = _parse_stdout(capsys)
    assert rows[0]["stdout"]["dup_of"] == "d1"


def test_metrics_helpers():
    row = {"stdout": {"bytes": 400}, "stderr": {"bytes": 8}}
    pub = {"id": "a", "status": "ok"}
    assert _metrics.baseline_tokens(row) == 102
    assert _metrics.emitted_tokens(pub) == _metrics.tokens_count(json.dumps(pub))
    assert _metrics.emitted_gain([row], [pub]) == {
        "baseline_tokens": 102,
        "emitted_tokens": _metrics.emitted_tokens(pub),
        "net_saved": 102 - _metrics.emitted_tokens(pub),
    }
    assert _metrics.baseline_tokens({}) == 0


def test_append_emit_metrics_writes_records(tmp_path, monkeypatch):
    from multi_cli import store
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    _metrics.append_emit_metrics(
        [{"id": "a", "stdout": {"bytes": 40}}], [{"id": "a"}], 40)
    records = [json.loads(x) for x in
               (store.metrics_path()).read_text().splitlines()]
    assert [r["kind"] for r in records] == ["emit", "batch"]
    assert records[0]["id"] == "a" and records[1]["rows"] == 1
    assert records[1]["tokens_emitted"] == records[0]["tokens_emitted"] + 10
    assert records[1]["net_saved"] == records[1]["tokens_baseline"] \
        - records[1]["tokens_emitted"]


def test_append_emit_metrics_ignores_length_mismatch(tmp_path, monkeypatch):
    from multi_cli import store
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    _metrics.append_emit_metrics([{"id": "a"}], [])
    assert not (store.metrics_path()).exists()


def test_emit_keeps_defaults_when_requested(capsys):
    from multi_cli import cli

    assert cli.emit_jsonl([{"id": "a"}], {"total": 1}, 1024) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert meta["hint"] == "" and meta["truncated"] is False

    assert cli.emit_jsonl([{"id": "a"}], {"total": 1}, 1024,
                          keep_defaults=False) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert "hint" not in meta and "truncated" not in meta

    assert cli.emit_budget_jsonl([{"id": "a"}], {"total": 1}, 1024,
                                 keep_defaults=False) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert "hint" not in meta and "truncated" not in meta

    assert cli.emit_budget_jsonl([{"id": "a"}], {"hint": "boom"}, 1024,
                                 keep_defaults=False) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert meta["hint"] == "boom"

    assert cli.emit_jsonl([{"id": "a"}], {"truncated": True}, 1024,
                          keep_defaults=False) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert meta["truncated"] is True and "hint" not in meta

    assert cli.emit_budget_jsonl([{"id": "a"}], {"truncated": True}, 1024,
                                 keep_defaults=False) == 0
    meta = json.loads(capsys.readouterr().out.splitlines()[-1])["_meta"]
    assert meta["truncated"] is True and "hint" not in meta


def _hook_post(capsys, monkeypatch):
    from multi_cli import hooks

    monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({
        "tool_input": {"command": "git status"},
        "tool_response": {"stdout": "On branch master\n", "stderr": "",
                          "exitCode": 0},
    })))
    assert hooks.post() == 0
    return json.loads(capsys.readouterr().out)


def test_hook_summary_hides_applied_and_plugin_by_default(capsys, monkeypatch):
    summary = _hook_post(capsys, monkeypatch)
    assert summary["hook"] == "multi-cli"
    assert "applied" not in summary and "plugin" not in summary


def test_hook_summary_keeps_applied_in_full_mode(capsys, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_ROW", "full")
    summary = _hook_post(capsys, monkeypatch)
    assert isinstance(summary["applied"], list)
    assert summary["plugin"]


def test_row_hint_only_on_failure_keeps_nondefault_state_hint():
    row = {"id": "x", "status": "ok", "processing": {"state": "skipped_no_answer"}, "hint": "h"}
    out = rowview.project_row(row, {"row": {"compact": True, "row_hint_only_on_failure": True}})
    assert out.get("hint") == "h"


def test_none_channel_kept_when_omit_disabled():
    row = {"id": "x", "status": "error", "stdout": None}
    out = rowview.project_row(row, {"row": {"compact": True, "omit_empty_channels": False}})
    assert out["stdout"] is None


def test_project_meta_success_hint_hidden():
    out = rowview.project_meta({"total": 1, "hint": "h"}, {"row": {"compact": True, "success_hint": False}})
    assert "hint" not in out


def test_order_row_non_dict_passthrough():
    assert rowview.order_row("x") == "x"
    assert rowview.order_row([1, 2]) == [1, 2]

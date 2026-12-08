"""Фиксация метрик: все пути записи (exec/search/hooks/bench) и хранилище."""
import json

import pytest

from multi_cli import exec as exec_mod
from multi_cli import search as search_mod
from multi_cli import store
from multi_cli.plugins import _metrics


def _records():
    path = store.metrics_path()
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _by_kind(kind):
    return [r for r in _records() if r.get("kind") == kind]


def test_metrics_path_and_dir(tmp_path):
    path = store.metrics_path("2020-01-02")
    assert path.parent == store.metrics_dir()
    assert path.name == "2020-01-02.jsonl"
    assert path.parent.is_dir()
    assert store.metrics_path().name.endswith(".jsonl")


def test_cleanup_metrics_removes_old_and_keeps_rest(tmp_path):
    base = store.metrics_dir()
    (base / "2000-01-01.jsonl").write_text("{}\n")
    (base / "2999-01-01.jsonl").write_text("{}\n")
    (base / "not-a-day.jsonl").write_text("{}\n")
    (base / "keep.txt").write_text("x")
    (base / "subdir").mkdir()
    link = base / "2001-01-01.jsonl"
    link.symlink_to(base / "keep.txt")
    assert store.cleanup_metrics(0) == 1
    assert not (base / "2000-01-01.jsonl").exists()
    assert (base / "2999-01-01.jsonl").exists()
    assert (base / "not-a-day.jsonl").exists()
    assert link.is_symlink()
    assert store.cleanup_metrics(0, root=tmp_path / "missing") == 0


def test_cleanup_metrics_survives_unlink_error(tmp_path, monkeypatch):
    base = store.metrics_dir()
    old = base / "2000-01-01.jsonl"
    old.write_text("{}\n")

    def boom(self, *a, **k):
        raise OSError("busy")

    monkeypatch.setattr(type(old), "unlink", boom)
    assert store.cleanup_metrics(0) == 0


def test_record_row_tolerates_lock_error_row():
    _metrics.record_row({"id": "x", "status": "error", "exit": 1, "ms": 0,
                         "error": "id is already in use"}, {"_batch_id": "b1"},
                        source="cmd")
    rec = _by_kind("row")[-1]
    assert rec["batch_id"] == "b1"
    assert rec["bytes"] == {"stdout": 0, "stderr": 0, "read": 0, "binary": 0,
                            "view": 0, "errors_lines": 0}
    assert rec["tokens_est"] == 0 and rec["tokens_saved"] == 0
    assert rec["dup_of"] is None and rec["plugin"] is None


def test_record_row_channel_edge_cases():
    row = {"id": "y", "stdout": {"bytes": "12"}, "read": "not-a-dict",
           "view": {"bytes": 4, "based_on": "sha"}, "errors": {"count": 2}}
    _metrics.record_row(row, None, source="read")
    rec = _by_kind("row")[-1]
    assert rec["bytes"]["stdout"] == 12
    assert rec["bytes"]["read"] == 0
    assert rec["bytes"]["view"] == 4
    assert rec["bytes"]["errors_lines"] == 2
    assert rec["view_based_on"] == "sha"
    assert rec["batch_id"].startswith("adhoc-")
    _metrics.record_row({"id": "y2", "stdout": {"bytes": "abc"}}, None)
    assert _by_kind("row")[-1]["bytes"]["stdout"] == 0


def test_record_row_dedup_and_disabled():
    row = {"id": "z", "stdout": {"bytes": 40, "dup_of": "prev"}}
    _metrics.record_row(row, {"_batch_id": "b2", "metrics": {"enabled": False}})
    assert not [r for r in _by_kind("row") if r["id"] == "z"]
    _metrics.record_row(row, {"_batch_id": "b2", "metrics": "nope"})
    rec = [r for r in _by_kind("row") if r["id"] == "z"][-1]
    assert rec["dup_of"] == "prev"
    assert rec["batch_id"] == "b2"


def test_record_expand_and_disabled():
    _metrics.record_expand("id1", "stdout", 12, view=True,
                           cfg={"_batch_id": "b3"})
    rec = _by_kind("expand")[-1]
    assert rec["bytes_emitted"] == 12 and rec["channel"] == "stdout"
    assert rec["view"] is True
    _metrics.record_expand("id2", "stdout", 1, cfg={"metrics": {"enabled": False}})
    assert not [r for r in _by_kind("expand") if r["id"] == "id2"]


def test_append_emit_metrics_variants():
    rows = [
        {"id": "a", "stdout": {"bytes": 40}, "status": "ok",
         "processing": {"state": "applied"}},
        {"id": "b", "read": {"bytes": 8}, "status": "error",
         "processing": {"state": "skipped_duplicate"}},
        {"id": "c", "stdout": {"bytes": 4}, "status": "timeout",
         "processing": {"state": "raw_bypass"}},
        {"id": "d", "stdout": {"bytes": 4}, "status": "skipped"},
    ]
    published = [{"id": r["id"]} for r in rows]
    _metrics.append_emit_metrics(rows, published, 40, cfg={"_batch_id": "b4"},
                                 emitted_bytes=123, output_truncated=True)
    batch = _by_kind("batch")[-1]
    assert batch["rows"] == 4
    assert batch["rows_by_source"] == {"cmd": 3, "read": 1}
    assert batch["rows_by_state"]["ok"] == 1
    assert batch["rows_by_state"]["error"] == 1
    assert batch["rows_by_state"]["timeout"] == 1
    assert batch["rows_by_state"]["skipped"] == 1
    assert batch["rows_by_state"]["duplicate"] == 1
    assert batch["rows_by_state"]["raw"] == 1
    assert batch["bytes_emitted"] == 123
    assert batch["output_truncated"] is True
    assert batch["tokens_emitted"] == 123 // 4
    _metrics.append_emit_metrics(rows, published[:1], 0)
    _metrics.append_emit_metrics(rows, published, 0,
                                 cfg={"metrics": {"enabled": False}})
    assert len(_by_kind("batch")) == 1


def test_record_search_hook_bench():
    _metrics.record_search({}, 0)
    assert not _by_kind("search")
    _metrics.record_search({"mode": "tree", "bytes_baseline": 100,
                            "bytes_emitted": 20, "patterns": 2, "files": 1,
                            "matches_total": 3, "matches_shown": 1,
                            "truncated": True, "filter": True,
                            "matches_file_bytes": 90, "overflow_file_bytes": 5},
                           0, cfg={"_batch_id": "b5"})
    rec = _by_kind("search")[-1]
    assert rec["mode"] == "tree" and rec["baseline_kind"] == "reconstructed_grep"
    assert rec["net_saved"] == 25 - 5

    _metrics.record_hook("pre", deny_reason="streaming",
                         payload={"session_id": "s"})
    assert _by_kind("hook")[-1]["deny_reason"] == "streaming"
    _metrics.record_hook("post", bytes_baseline=40, bytes_emitted=8,
                         cfg={"metrics": {"enabled": False}})
    assert len(_by_kind("hook")) == 1

    _metrics.record_bench("tasks", {"tasks": 2, "passed": 1, "tokens_raw": 10,
                                    "tokens_used": 4}, 20)
    rec = _by_kind("bench")[-1]
    assert rec["tasks"] == 2 and rec["bytes_baseline"] == 40
    _metrics.record_bench("tasks", "not-a-dict", 10)
    _metrics.record_bench("ab", {"trials": 4, "runs": 2, "tool_calls": 8}, 10,
                          cfg={"metrics": {"enabled": False}})
    assert len(_by_kind("bench")) == 1


def test_exec_batch_records_rows_and_batch(capsys):
    assert exec_mod.main(["--cmd", "id=m1 :: printf hello",
                          "--cmd", "id=m2 :: printf hello"]) == 0
    capsys.readouterr()
    rows = _by_kind("row")
    assert {r["id"] for r in rows} == {"m1", "m2"}
    assert [r["source"] for r in rows] == ["cmd", "cmd"]
    assert rows[1]["dup_of"] == "m1"
    assert rows[1]["bytes"]["stdout"] == 5
    batch = _by_kind("batch")[-1]
    assert batch["rows"] == 2
    assert batch["bytes_emitted"] > 0
    assert {r["batch_id"] for r in rows} == {batch["batch_id"]}
    assert batch["session"].startswith(("kilo:", "shell:", "claude:", "opencode:"))


def test_exec_read_raw_and_expand_records(capsys, tmp_path):
    source = tmp_path / "f.txt"
    source.write_text("line\n")
    assert exec_mod.main(["--read", f"id=r1 :: {source}"]) == 0
    assert exec_mod.main(["--cmd", "id=raw1 :: printf x", "--raw"]) == 0
    capsys.readouterr()
    assert {r["source"] for r in _by_kind("row")} == {"read", "cmd"}
    assert [r for r in _by_kind("row") if r["id"] == "raw1"][0]["state"] == "raw_bypass"

    assert exec_mod.main(["--expand", "r1", "--text"]) == 0
    capsys.readouterr()
    expand = _by_kind("expand")[-1]
    assert expand["id"] == "r1" and expand["bytes_emitted"] == 5
    assert expand["channel"] == "read"

    assert exec_mod.main(["--symbols", str(source)]) == 0
    capsys.readouterr()
    assert _by_kind("symbols")[-1]["channel"] == "symbols"


def test_exec_group_expand_records_bytes(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "access.log").write_text(
        "10.0.0.1 - - [x] \"GET /a HTTP/1.1\" 200\n"
        "10.0.0.2 - - [x] \"GET /b HTTP/1.1\" 200\n", encoding="utf-8")
    assert exec_mod.main(["--cmd", "id=tg :: cat access.log",
                          "--attr", "treegroup.01=^(\\S+)"]) in (0, 1)
    capsys.readouterr()
    assert exec_mod.main(["--expand", "tg", "--group", "0"]) == 0
    capsys.readouterr()
    rec = _by_kind("expand")[-1]
    assert rec["channel"] == "groups" and rec["bytes_emitted"] > 0
    # прямой вызов без stats: путь «stats is None» тоже должен работать
    assert exec_mod._expand_id("tg", group=0) == 0
    capsys.readouterr()


def test_exec_survives_metrics_cleanup_failure(capsys, monkeypatch):
    def boom(*a, **k):
        raise OSError("busy")

    monkeypatch.setattr(store, "cleanup_metrics", boom)
    assert exec_mod.main(["--cmd", "id=cl :: printf x"]) == 0
    capsys.readouterr()
    assert _by_kind("row")[-1]["id"] == "cl"


def test_exec_budget_path_records_actual_bytes(capsys, cfg_factory):
    cfg_factory({"max_output_tokens": 8})
    assert exec_mod.main(["--cmd", "id=big :: printf '%s' " + "x" * 400]) in (0, 1)
    capsys.readouterr()
    batch = _by_kind("batch")[-1]
    assert batch["output_truncated"] is True
    assert batch["bytes_emitted"] <= 32 + 64


def test_search_records_one_metric(capsys, sample_tree):
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order"]) == 0
    capsys.readouterr()
    rec = _by_kind("search")[-1]
    assert rec["mode"] == "tree"
    assert rec["bytes_baseline"] > 0
    assert rec["matches_total"] >= 1
    assert len(_by_kind("search")) == 1


def test_search_no_matches_and_empty_stats(capsys, tmp_path):
    (tmp_path / "a.txt").write_text("nothing\n")
    assert search_mod.main(["--root", str(tmp_path), "--pattern", "zzz"]) == 1
    capsys.readouterr()
    rec = _by_kind("search")[-1]
    assert rec["mode"] == "empty" and rec["bytes_emitted"] > 0
    assert search_mod._publish_note(None, "tree", [], None) is None
    assert search_mod._baseline_bytes([{"file": "f", "line": 1, "match": "m",
                                        "ctx_before": [{"text": "b"}],
                                        "ctx_after": ["c"]}]) > 0
    # stats без meta и прямой вызов _main без stats
    stats = {}
    search_mod._publish_note(stats, "tree", [], None)
    assert stats["bytes_baseline"] == 0 and "matches_shown" not in stats
    assert search_mod._main(["--root", str(tmp_path), "--pattern", "zzz"]) == 1
    capsys.readouterr()


def test_search_only_matching_variants(capsys, sample_tree):
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order",
                            "--only-matching", "--count"]) == 0
    capsys.readouterr()
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order",
                            "--only-matching", "--invert-match"]) in (0, 1)
    capsys.readouterr()
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order",
                            "--files-with-matches"]) == 0
    capsys.readouterr()


def test_search_flat_and_count_modes(capsys, sample_tree):
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order",
                            "--flat"]) == 0
    capsys.readouterr()
    assert _by_kind("search")[-1]["mode"] == "flat"
    assert search_mod.main(["--root", str(sample_tree), "--pattern", "order",
                            "--count"]) == 0
    capsys.readouterr()
    assert _by_kind("search")[-1]["mode"] == "count"


def test_hooks_record_pre_and_post(capsys, monkeypatch):
    from multi_cli import hooks
    monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
    monkeypatch.setattr(hooks.sys, "stdin", _Stdin(json.dumps(
        {"tool_input": {"command": "git status"}, "session_id": "sess-1"})))
    assert hooks.pre() == 0
    monkeypatch.setattr(hooks.sys, "stdin", _Stdin(json.dumps(
        {"tool_input": {"command": "git status"},
         "tool_response": {"stdout": "on branch\n", "stderr": "", "exitCode": 0},
         "session_id": "sess-1"})))
    assert hooks.post() == 0
    capsys.readouterr()
    events = [r["event"] for r in _by_kind("hook")]
    assert events == ["post"] or events == ["pre", "post"]
    post = _by_kind("hook")[-1]
    assert post["bytes_baseline"] >= len("on branch\n")
    assert post["bytes_emitted"] > 0


def test_hooks_pre_deny_records(capsys, monkeypatch):
    from multi_cli import hooks
    monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
    monkeypatch.setattr(hooks.sys, "stdin", _Stdin(json.dumps(
        {"tool_input": {"command": "tail -f log"}})))
    assert hooks.pre() == 0
    capsys.readouterr()
    assert _by_kind("hook")[-1]["deny_reason"]


def test_bench_records(capsys, tmp_path):
    from multi_cli import bench
    tasks = tmp_path / "tasks.json"
    tasks.write_text(json.dumps([{"id": "t", "cmd": "printf fact",
                                  "must_preserve": ["fact"]}]))
    assert bench.main([str(tasks)]) == 0
    capsys.readouterr()
    rec = _by_kind("bench")[-1]
    assert rec["mode"] == "tasks" and rec["tasks"] == 1
    assert rec["bytes_emitted"] > 0


class _Stdin:
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text


def test_metrics_disabled_writes_nothing(capsys, cfg_factory):
    cfg_factory({"metrics": {"enabled": False}})
    assert exec_mod.main(["--cmd", "id=off :: printf x"]) == 0
    capsys.readouterr()
    assert not _by_kind("row")
    assert not _by_kind("batch")

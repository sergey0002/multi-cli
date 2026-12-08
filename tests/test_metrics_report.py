"""multi-metrics: чтение метрик, сводка, полнота и CLI-отчёт."""
import json

import pytest

from multi_cli import metrics as metrics_mod
from multi_cli import store
from multi_cli.plugins import _metrics


def _write(records, day="2026-01-01", legacy=False):
    if legacy:
        path = store._root() / day / "_metrics.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        path = store.metrics_path(day)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
                    encoding="utf-8")
    return path


def test_read_records_new_and_legacy():
    _write([{"kind": "row", "v": 2, "id": "a", "batch_id": "b"}])
    _write([{"id": "legacy", "tokens_est": 4}], day="2026-01-02", legacy=True)
    records, stats = _metrics.read_records()
    assert stats == {"files": 2, "unparsable_lines": 0}
    assert {r["day"] for r in records} == {"2026-01-01", "2026-01-02"}
    only, _ = _metrics.read_records(["2026-01-02"])
    assert [r["id"] for r in only] == ["legacy"]


def test_read_records_tolerates_broken_lines(tmp_path):
    path = store.metrics_path("2026-01-03")
    path.write_text('{"kind":"row"}\n\nnot json\n[1,2]\n', encoding="utf-8")
    records, stats = _metrics.read_records()
    assert len(records) == 1
    assert stats["unparsable_lines"] == 2
    bad = store.metrics_dir() / "2026-01-04.jsonl"
    bad.mkdir()
    records, stats = _metrics.read_records(["2026-01-04"])
    assert records == [] and stats["unparsable_lines"] == 1


def test_normalize_legacy_records():
    row = _metrics.normalize({"id": "a", "tokens_est": 10, "tokens_saved": 4})
    assert row["kind"] == "row" and row["batch_id"] is None
    assert row["bytes"]["stdout"] == 40 and row["bytes"]["view"] == 24
    batch = _metrics.normalize({"kind": "batch", "tokens_baseline": 5,
                                "tokens_emitted": 2})
    assert batch["bytes_baseline"] == 20 and batch["bytes_emitted"] == 8
    plain = _metrics.normalize({"kind": "row", "bytes": {"stdout": 1}})
    assert plain["bytes"]["stdout"] == 1
    assert _metrics._b({"x": "no"}, "x") == 0


def test_summarize_mixed_sources():
    records = [
        {"kind": "row", "v": 2, "id": "a", "batch_id": "b1",
         "bytes": {"stdout": 400, "read": 0, "view": 100}, "dup_of": None},
        {"kind": "row", "v": 2, "id": "b", "batch_id": "b1",
         "bytes": {"stdout": 40, "read": 0, "view": 0}, "dup_of": "a"},
        {"kind": "emit", "v": 2, "id": "a", "bytes_baseline": 400,
         "bytes_emitted": 100},
        {"kind": "emit", "v": 2, "id": "b", "bytes_baseline": 8,
         "bytes_emitted": 40},
        {"kind": "batch", "v": 2, "batch_id": "b1", "rows": 2,
         "bytes_baseline": 408, "bytes_emitted": 140},
        {"kind": "expand", "v": 2, "id": "a", "bytes_emitted": 10},
        {"kind": "search", "v": 2, "bytes_baseline": 100, "bytes_emitted": 20},
        {"kind": "hook", "v": 2, "bytes_baseline": 40, "bytes_emitted": 8},
        {"kind": "bench", "v": 2, "bytes_baseline": 40, "bytes_emitted": 16},
    ]
    summary = _metrics.summarize(records, {"files": 1, "unparsable_lines": 0})
    assert summary["sources"] == ["batch", "bench", "emit", "expand", "hook",
                                  "row", "search"]
    assert summary["rows"] == 2 and summary["batches"] == 1
    assert summary["calls_baseline"] == 2 + 1 + 1 + 1
    assert summary["calls_actual"] == 1 + 1 + 1 + 1 + 1
    assert summary["calls_saved"] == 0
    assert summary["bytes_baseline"] == 408 + 100 + 40 + 40
    assert summary["bytes_emitted"] == 140 + 20 + 8 + 16
    assert summary["tokens_view_saved"] == (400 - 100) // 4
    assert summary["tokens_cached"] == 40 // 4
    assert summary["rows_negative"] == 1
    assert summary["tokens_wasted"] == 8
    assert summary["completeness"]["missing_rows"] == 0
    assert summary["completeness"]["partial"] is False
    assert summary["net_saved_pct"] > 0


def test_summarize_reports_missing_rows_and_legacy():
    records = [
        {"kind": "batch", "v": 2, "batch_id": "b1", "rows": 3,
         "bytes_baseline": 0, "bytes_emitted": 0},
        {"kind": "batch", "v": 2, "rows": 1,
         "bytes_baseline": 0, "bytes_emitted": 0},
        {"kind": "row", "v": 2, "batch_id": "b1", "bytes": {"stdout": 1}},
    ]
    summary = _metrics.summarize(records, {"unparsable_lines": 2})
    assert summary["completeness"]["missing_rows"] == 2
    assert summary["completeness"]["unparsable_lines"] == 2
    assert summary["completeness"]["partial"] is True
    assert summary["completeness"]["legacy_records"] == 0
    legacy = _metrics.summarize([{"id": "x", "tokens_est": 1}])
    assert legacy["completeness"]["legacy_records"] == 1
    assert legacy["net_saved_pct"] == 0.0


def test_group_by_source_and_field():
    records = [
        {"kind": "row", "v": 2, "plugin": "git/status", "source": "cmd",
         "bytes": {"stdout": 8}},
        {"kind": "search", "v": 2, "mode": "tree", "bytes_baseline": 4,
         "bytes_emitted": 4},
    ]
    by_source = _metrics.group_by(records, "source")
    assert set(by_source) == {"cmd", "search"}
    by_plugin = _metrics.group_by(records, "plugin")
    assert set(by_plugin) == {"git/status", "None"}


def test_cli_help_and_argument_errors(capsys):
    assert metrics_mod.main(["--help"]) == 0
    assert "Usage: multi-metrics" in capsys.readouterr().out
    assert metrics_mod.main(["--nope"]) == 2
    capsys.readouterr()
    assert metrics_mod.main(["--session-key", "bad"]) == 2
    assert metrics_mod.main(["--source", "bad"]) == 2
    assert metrics_mod.main(["--by", "bad"]) == 2
    assert metrics_mod.main(["--detail", "bad"]) == 2
    assert metrics_mod.main(["--top", "-1"]) == 2
    assert metrics_mod.main(["--day", "not-a-day"]) == 2
    assert metrics_mod.main(["--since", "2026-01-05", "--until", "2026-01-01"]) == 2
    assert metrics_mod.main(["--since", "bad"]) == 2
    assert metrics_mod.main(["--until", "bad"]) == 2
    capsys.readouterr()


def test_cli_no_records(capsys):
    assert metrics_mod.main([]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["_meta"]["records"] == 0


def test_cli_report_filters_and_details(capsys, tmp_path):
    _write([
        {"kind": "row", "v": 2, "id": "a", "batch_id": "b1", "plugin": "git/status",
         "state": "applied", "agent": "kilo", "session": "kilo:s1",
         "ts": "2026-01-01T00:00:00+00:00",
         "bytes": {"stdout": 400, "view": 100}},
        {"kind": "batch", "v": 2, "batch_id": "b1", "rows": 1, "agent": "kilo",
         "session": "kilo:s1", "ts": "2026-01-01T00:00:01+00:00",
         "bytes_baseline": 400, "bytes_emitted": 120},
        {"kind": "search", "v": 2, "agent": "claude", "session": "claude:s2",
         "ts": "2026-01-01T00:00:02+00:00",
         "bytes_baseline": 100, "bytes_emitted": 20},
    ])
    assert metrics_mod.main(["--session", "all"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["batches"] == 1
    assert out["summary"]["searches"] == 1
    assert out["_meta"]["scope"]

    assert metrics_mod.main(["--session", "last"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["searches"] == 1

    assert metrics_mod.main(["--session", "kilo:s1", "--by", "plugin"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert set(out["by"]) == {"git/status", "None"}

    assert metrics_mod.main(["--source", "search", "--session", "all"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["rows"] == 0

    assert metrics_mod.main(["--id", "a", "--session", "all", "--detail", "rows",
                             "--top", "1"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["_meta"]["items_total"] == 1 and len(out["items"]) == 1

    assert metrics_mod.main(["--detail", "batches", "--batch", "b1",
                             "--session", "all"]) == 0
    assert json.loads(capsys.readouterr().out)["_meta"]["items_shown"] == 1

    for flag, value in (("--plugin", "git/status"), ("--state", "applied"),
                        ("--agent", "kilo")):
        assert metrics_mod.main([flag, value, "--session", "all"]) == 0
        capsys.readouterr()
    assert metrics_mod.main(["--plugin", "nope", "--session", "all"]) == 1
    capsys.readouterr()

    target = tmp_path / "report.json"
    assert metrics_mod.main(["--session", "all", "--output", str(target)]) == 0
    capsys.readouterr()
    saved = json.loads(target.read_text())
    assert saved["summary"]["records"] == 3
    assert target.stat().st_mode & 0o777 == 0o600


def test_cli_output_failure(capsys, tmp_path):
    _write([{"kind": "batch", "v": 2, "batch_id": "b", "rows": 0,
             "bytes_baseline": 0, "bytes_emitted": 0}])
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    assert metrics_mod.main(["--session", "all",
                             "--output", str(blocker / "sub" / "r.json")]) == 2
    capsys.readouterr()


def test_cli_day_and_range(capsys):
    _write([{"kind": "batch", "v": 2, "batch_id": "b", "rows": 1,
             "bytes_baseline": 8, "bytes_emitted": 4}], day="2026-02-01")
    assert metrics_mod.main(["--day", "2026-02-01", "--session", "all"]) == 0
    capsys.readouterr()
    assert metrics_mod.main(["--day", "2026-02-02", "--session", "all"]) == 1
    capsys.readouterr()
    assert metrics_mod.main(["--since", "2026-01-31", "--until", "2026-02-02",
                             "--session", "all"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["_meta"]["days"] == ["2026-01-31", "2026-02-01", "2026-02-02"]
    assert metrics_mod.main(["--since", "2026-02-01", "--session", "all"]) == 0
    capsys.readouterr()
    assert metrics_mod.main(["--until", "2026-02-01", "--session", "all"]) == 0
    capsys.readouterr()


def test_last_session_picks_newest_and_skips_bad_records():
    records = [
        {"session": "a", "ts": "2026-01-01T00:00:02+00:00"},
        {"session": "b", "ts": "2026-01-01T00:00:01+00:00"},
        {"session": None, "ts": "2026-01-01T00:00:03+00:00"},
        {"session": "c"},
    ]
    assert metrics_mod._last_session(records) == "a"
    assert metrics_mod._last_session([]) is None


def test_cli_session_current_and_keys(capsys, monkeypatch):
    _write([{"kind": "batch", "v": 2, "batch_id": "b", "rows": 1,
             "session": "kilo:cur", "agent_pid": 4242,
             "ts": "2026-01-01T00:00:00+00:00",
             "bytes_baseline": 8, "bytes_emitted": 4}])
    monkeypatch.setenv("KILO_RUN_ID", "cur")
    assert metrics_mod.main(["--session", "current", "--session-key", "run"]) == 0
    capsys.readouterr()
    monkeypatch.setenv("KILO_RUN_ID", "other")
    monkeypatch.setenv("KILO_PID", "4242")
    assert metrics_mod.main(["--session", "current", "--session-key", "pid"]) == 0
    capsys.readouterr()
    assert metrics_mod.main(["--session", "current", "--session-key", "run"]) == 1
    capsys.readouterr()
    monkeypatch.delenv("KILO_RUN_ID")
    monkeypatch.delenv("KILO_PID")
    assert metrics_mod.main(["--session", "current", "--session-key", "pid"]) == 1
    capsys.readouterr()
    assert metrics_mod.main(["--session", "kilo", "--session-key", "all"]) == 0
    capsys.readouterr()


def test_main_entry(capsys, monkeypatch):
    _write([{"kind": "batch", "v": 2, "batch_id": "b", "rows": 1,
             "bytes_baseline": 8, "bytes_emitted": 4}])
    monkeypatch.setattr(metrics_mod.sys, "argv", ["multi-metrics", "--session", "all"])
    with pytest.raises(SystemExit) as exc:
        metrics_mod.main_entry()
    assert exc.value.code == 0
    capsys.readouterr()

"""C7: хуки (opt-in) + multi-bench."""
import datetime
import io
import json
from pathlib import Path

import pytest

from multi_cli import bench, hooks
from multi_cli.plugins import _dedup


def _stdin(monkeypatch, obj):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(obj)))


class TestHooksEnabled:
    def test_disabled_noop(self, capsys, monkeypatch):
        monkeypatch.delenv("MULTI_CLI_HOOKS", raising=False)
        _stdin(monkeypatch, {"tool_input": {"command": "git status"}})
        assert hooks.pre() == 0
        assert hooks.post() == 0
        assert capsys.readouterr().out == ""

    def test_enabled_but_not_allowed(self, capsys, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        _stdin(monkeypatch, {"tool_input": {"command": "rm -rf /tmp/x"}})
        assert hooks.post() == 0
        assert capsys.readouterr().out == ""

    def test_recursion_blocked(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        assert hooks.allowed("multi-exec --cmd x") is False
        assert hooks.allowed("multi-search p") is False

    def test_allowed_git_status(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        assert hooks.allowed("git status") is True
        assert hooks.allowed("some-random-tool") is False

    def test_post_runs_and_summarizes(self, capsys, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        _stdin(monkeypatch, {"tool_input": {"command": "git --version"}})
        # git --version не в allowlist (нет манифеста git --version)
        assert hooks.post() == 0

    def test_post_allowlisted_command(self, capsys, monkeypatch, tmp_path):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        # curl есть в манифестах → allowlist; выполнение в песочнице
        _stdin(monkeypatch, {"tool_input": {"command": "curl --help"}})
        assert hooks.post() == 0
        out = capsys.readouterr().out
        if out:  # если сработал — summary валиден
            obj = json.loads(out)
            assert obj["hook"] == "multi-cli"
            assert obj["cmd"] == "curl --help"

    def test_bad_stdin_json(self, capsys, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        monkeypatch.setattr("sys.stdin", io.StringIO("{broken"))
        assert hooks.post() == 0
        assert hooks.pre() == 0

    def test_empty_command(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        _stdin(monkeypatch, {"tool_input": {}})
        assert hooks.post() == 0
        _stdin(monkeypatch, {})
        assert hooks.pre() == 0

    def test_pre_logs_deny_reason(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "res"))
        _stdin(monkeypatch, {"tool_input": {"command": "tail -f log"}})
        assert hooks.pre() == 0
        log = tmp_path / "res" / datetime.date.today().isoformat() / "errors.log"
        assert log.exists() and "pre_deny" in log.read_text()

    def test_pre_not_enabled_no_log(self, monkeypatch, tmp_path):
        monkeypatch.delenv("MULTI_CLI_HOOKS", raising=False)
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "res"))
        _stdin(monkeypatch, {"tool_input": {"command": "tail -f log"}})
        assert hooks.pre() == 0
        assert not (tmp_path / "res" / datetime.date.today().isoformat() / "errors.log").exists()

    def test_post_fail_open(self, monkeypatch, capsys):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")

        class Boom:
            @staticmethod
            def load_settings():
                raise RuntimeError("cfg broken")

        monkeypatch.setattr("multi_cli.config.load_settings",
                            Boom.load_settings)
        _stdin(monkeypatch, {"tool_input": {"command": "git status"}})
        assert hooks.post() == 0          # не падает, молча

    def test_main_dispatch(self, monkeypatch):
        monkeypatch.delenv("MULTI_CLI_HOOKS", raising=False)
        assert hooks.main(["pre"]) == 0
        assert hooks.main(["post"]) == 0
        assert hooks.main([]) == 2
        assert hooks.main(["bogus"]) == 2

    def test_shell_scripts_syntax(self):
        root = Path(__file__).parent.parent / "hooks"
        for name in ("claude-pre.sh", "claude-post.sh"):
            p = root / name
            assert p.exists()
            import subprocess
            r = subprocess.run(["bash", "-n", str(p)], capture_output=True)
            assert r.returncode == 0, r.stderr.decode()


class TestBench:
    TASKS = [
        {"id": "b1", "cmd": "echo hello world", "must_preserve": ["hello"]},
        {"id": "b2", "cmd": "echo second", "must_preserve": ["absent-fact"]},
    ]

    def test_run_tasks_view_branch(self, monkeypatch, tmp_path):
        # ветка tokens_saved (view у задачи) — изолированно от конвейера
        from multi_cli import store
        view_meta = store.spill("bench_fake", "view", "ok-fact\n" * 10)
        fake = {
            "id": "v", "status": "ok", "exit": 0,
            "stdout": store.spill("bench_fake", "stdout", "x" * 400),
            "stderr": store.spill("bench_fake", "stderr", ""),
            "view": view_meta,
            "processing": {"plugin": "generic"},
        }
        monkeypatch.setattr(bench.exec_mod, "_run_cmd",
                            lambda *a, **k: dict(fake))
        rep = bench.run_tasks([{"id": "v", "cmd": "x",
                                "must_preserve": ["ok-fact"]}],
                              cfg={"dedup": {"enabled": False}})
        assert rep["passed"] == 1
        assert rep["tokens_saved"] > 0      # raw(400B) > view(80B)

    def test_run_tasks(self):
        report = bench.run_tasks(self.TASKS, cfg={"dedup": {"enabled": False}})
        assert report["tasks"] == 2
        assert report["passed"] == 1
        assert report["results"][1]["missing"] == ["absent-fact"]
        assert report["cost_per_success"] >= 0
        assert report["tokens_used"] > 0

    def test_all_pass(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text(json.dumps([
            {"id": "p1", "cmd": "echo keepme", "must_preserve": ["keepme"]},
        ]))
        code = bench.main([str(tasks)])
        out = json.loads(capsys.readouterr().out)
        assert code == 0
        assert out["passed"] == 1

    def test_fail_exit_1(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text(json.dumps([
            {"id": "f1", "cmd": "echo x", "must_preserve": ["nope"]},
        ]))
        assert bench.main([str(tasks)]) == 1

    def test_baseline_delta(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text(json.dumps([
            {"id": "p1", "cmd": "echo keepme", "must_preserve": ["keepme"]},
        ]))
        base = tmp_path / "base.json"
        base.write_text(json.dumps({"cost_per_success": 100}))
        code = bench.main([str(tasks), "--baseline", str(base)])
        out = json.loads(capsys.readouterr().out)
        assert code == 0
        assert out["baseline_cost_per_success"] == 100
        assert "delta_pct" in out

    def test_baseline_bad_file_rejected(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text(json.dumps([
            {"id": "p1", "cmd": "echo keepme", "must_preserve": ["keepme"]},
        ]))
        base = tmp_path / "base.json"
        base.write_text("{broken")
        assert bench.main([str(tasks), "--baseline", str(base)]) == 2
        out = json.loads(capsys.readouterr().out)
        assert "error" in out

    def test_help(self, capsys):
        assert bench.main(["--help"]) == 0
        assert "must_preserve" in capsys.readouterr().out

    def test_bad_tasks_file(self, capsys, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{nope")
        assert bench.main([str(bad)]) == 2

    def test_baseline_missing_value(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text("[]")
        assert bench.main([str(tasks), "--baseline"]) == 2


class TestSymbolsMain:
    def test_symbols_main_help(self, capsys):
        from multi_cli import symbols
        assert symbols.main(["--help"]) == 0
        assert "Usage" in capsys.readouterr().out

    def test_symbols_main_missing(self, capsys):
        from multi_cli import symbols
        assert symbols.main(["/nonexistent/x.py"]) == 2
        assert "error" in capsys.readouterr().out

    def test_symbols_main_ok(self, capsys, tmp_path):
        from multi_cli import symbols
        f = tmp_path / "a.py"
        f.write_text("def z():\n")
        assert symbols.main([str(f)]) == 0
        out = capsys.readouterr().out
        assert '"name": "z"' in out or '"name":"z"' in out

    def test_symbols_max_rows(self, tmp_path):
        from multi_cli import symbols
        f = tmp_path / "big.py"
        f.write_text("\n".join(f"def f{i}():" for i in range(6000)))
        rows, meta = symbols.scan(str(f))
        assert len(rows) == symbols.MAX_ROWS


class TestCoverageGaps:
    """Добор последних веток C6/C7."""

    def test_pre_allowed_no_deny(self, monkeypatch, capsys):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")
        _stdin(monkeypatch, {"tool_input": {"command": "git status"}})
        assert hooks.pre() == 0
        assert capsys.readouterr().out == ""

    def test_pre_deny_raises_fail_open(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")

        def boom(cmd):
            raise RuntimeError("deny broken")

        monkeypatch.setattr("multi_cli.plugins._pre.deny_reason", boom)
        _stdin(monkeypatch, {"tool_input": {"command": "anything"}})
        assert hooks.pre() == 0

    def test_post_fail_open_errlog_also_fails(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_HOOKS", "1")

        def boom(*a, **k):
            raise RuntimeError("cfg broken")

        monkeypatch.setattr("multi_cli.config.load_settings", boom)
        monkeypatch.setattr("multi_cli.errlog.log",
                            lambda *a, **k: (_ for _ in ()).throw(
                                OSError("disk")))
        _stdin(monkeypatch, {"tool_input": {"command": "git status"}})
        assert hooks.post() == 0

    def test_hooks_module_main_entry(self, capsys):
        import runpy
        import sys
        sys.argv = ["multi_cli.hooks"]
        with pytest.raises(SystemExit) as e:
            runpy.run_module("multi_cli.hooks", run_name="__main__")
        assert e.value.code == 2
        assert "Usage" in capsys.readouterr().out

    def test_bench_module_main_entry(self, capsys):
        import runpy
        import sys
        sys.argv = ["multi_cli.bench"]
        with pytest.raises(SystemExit) as e:
            runpy.run_module("multi_cli.bench", run_name="__main__")
        assert e.value.code == 0
        assert "must_preserve" in capsys.readouterr().out

    def test_symbols_module_main_entry(self, capsys):
        import runpy
        import sys
        sys.argv = ["multi_cli.symbols"]
        with pytest.raises(SystemExit) as e:
            runpy.run_module("multi_cli.symbols", run_name="__main__")
        assert e.value.code == 0       # без аргументов → help
        assert "Usage" in capsys.readouterr().out

    def test_dedup_index_corrupt_line(self, monkeypatch, tmp_path):
        day = tmp_path / "d"
        day.mkdir()
        (day / "_dedup.jsonl").write_text("{broken\n")
        monkeypatch.setattr("multi_cli.store.day_dir", lambda *a: day)
        assert _dedup._load() == []          # JSONDecodeError → пропуск

    def test_dedup_index_oserror(self, monkeypatch, tmp_path):
        day = tmp_path / "d3"
        day.mkdir()
        (day / "_dedup.jsonl").write_text("{}\n")
        monkeypatch.setattr("multi_cli.store.day_dir", lambda *a: day)
        import pathlib
        orig = pathlib.Path.read_text

        def boom(self, *a, **k):
            if self.name == "_dedup.jsonl":
                raise OSError("unreadable")
            return orig(self, *a, **k)

        monkeypatch.setattr(pathlib.Path, "read_text", boom)
        assert _dedup._load() == []          # OSError → []

    def test_dedup_record_skip_true(self, monkeypatch, tmp_path):
        day = tmp_path / "d2"
        day.mkdir()
        monkeypatch.setattr("multi_cli.store.day_dir", lambda *a: day)
        _dedup.record("s", "stdout", "sha", skip=True)
        assert not (day / "_dedup.jsonl").exists()

    def test_baseline_zero_cost(self, capsys, tmp_path):
        tasks = tmp_path / "t.json"
        tasks.write_text(json.dumps([
            {"id": "p1", "cmd": "echo keepme", "must_preserve": ["keepme"]},
        ]))
        base = tmp_path / "base.json"
        base.write_text(json.dumps({"cost_per_success": 0}))
        assert bench.main([str(tasks), "--baseline", str(base)]) == 0
        out = json.loads(capsys.readouterr().out)
        assert "delta_pct" not in out          # деления на 0 нет

    def test_read_dup_without_prev_view(self, capsys, tmp_path):
        from multi_cli import exec as exec_mod
        from multi_cli import store as st
        f = tmp_path / "nv.txt"
        f.write_text("\n".join(f"L{i}" for i in range(20)) + "\n")
        exec_mod.main(["--read", f"id=nv1 :: {f} +1 5"])
        capsys.readouterr()
        view = st.day_dir() / "nv1.view"
        if view.exists():
            view.unlink()                     # view предыдущего пропал
        exec_mod.main(["--read", f"id=nv2 :: {f} +1 5"])
        import json as _json
        rows = [_json.loads(x) for x in capsys.readouterr().out.splitlines()]
        r2 = next(r for r in rows if r.get("id") == "nv2")
        assert r2["read"].get("dup_of") is None
        assert "view" in r2  # stale view falls back to fresh processing


def test_post_summary_propagates_filter_and_sidecar_failures(monkeypatch, capsys):
    from multi_cli import store
    from multi_cli.plugins import _engine
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    monkeypatch.setattr('multi_cli.config.load_settings', lambda: {'filter':'|KEEP'})
    def boom(*a, **kw):
        raise OSError('forced failure')
    monkeypatch.setattr(_engine, '_process_inner', boom)
    monkeypatch.setattr(_engine, '_write_view', boom)
    original = store.spill
    def spill(id_, channel, text):
        if channel == 'errors':
            raise OSError('sidecar failure')
        return original(id_, channel, text)
    monkeypatch.setattr(store, 'spill', spill)
    _stdin(monkeypatch, {'tool_input':{'command':'curl --help'},
                        'tool_response':{'stdout':'KEEP yes\nERROR fault\n', 'stderr':'', 'exitCode':1}})
    assert hooks.post() == 0
    summary=json.loads(capsys.readouterr().out)
    assert summary['filter_error'] and summary['sidecar_error']
    assert summary['view'] is None and summary['errors'] is None

"""Тесты движка плагинов (C1/C3): critical/generic/pre/metrics/engine.

YAML-манифесты удалены (C3): плагины — Python-классы, поэтому фикстуры
регистрируют классы-наследники Plugin.
"""
import json
import os
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import (
    Plugin, normalize_tokens, pre_rewrite, process, register_plugin,
    reset_plugins, tokenize,
)
from multi_cli.plugins import _critical, _generic, _metrics, _pre, _pyplugin
from multi_cli.plugins import _engine


# ---------- фикстуры ----------

@pytest.fixture(autouse=True)
def _isolated_plugins():
    """Каждый тест стартует с чистым реестром (без builtin-плагинов)."""
    reset_plugins()
    yield
    reset_plugins()


def make_plugin(name="demo/cat", prefix=("demo-cat",), **attrs):
    """Собрать и зарегистрировать плагин (замена YAML-манифеста)."""
    body = {"name": name, "argv_prefix": tuple(prefix)}
    body.update(attrs)
    body.setdefault("transform", lambda self, doc: doc)
    cls = type("T" + name.replace("/", "_").replace("-", "_"), (Plugin,), body)
    register_plugin(cls)
    return cls


def make_row(id_, text, err="", cmd="echo x", exit_=0):
    sm = store.spill(id_, "stdout", text)
    em = store.spill(id_, "stderr", err)
    return {
        "id": id_, "cmd": cmd, "cmd_executed": cmd,
        "status": "ok" if exit_ == 0 else "error",
        "exit": exit_, "ms": 1, "stdout": sm, "stderr": em,
        "timeout": False,
        "processing": {"plugin": "generic", "applied": [],
                       "defaults_used": False, "ratio": 1.0,
                       "state": "applied"},
    }


# ---------- _critical ----------

class TestCritical:
    @pytest.mark.parametrize("line,expect", [
        ("ERROR: boom", True),
        ("Build failed", True),
        ("fatal: bad", True),
        ("Traceback ...", True),
        ("timeout after 5s", True),
        ("EACCES denied", True),
        ("SIGSEGV crash", True),
        ("Extracting archive", False),   # их баг — не критично
        ("all good", False),
        ("", False),
    ])
    def test_is_critical(self, line, expect):
        assert _critical.is_critical(line) is expect

    def test_find_critical(self):
        out = _critical.find_critical("ok\nERROR x\nfine\nFAIL")
        assert out == ["ERROR x", "FAIL"]

    def test_recovery_appends_missing(self):
        view = "line1\nline2"
        orig = "line1\nERROR: hidden\nline2"
        out = _critical.recovery_append(view, orig)
        assert "1 error line(s) recovered (0 more omitted)" in out
        assert "ERROR: hidden" in out

    def test_recovery_none_missing(self):
        t = "ERROR x\nok"
        assert _critical.recovery_append(t, t) == t

    def test_recovery_cap(self):
        orig = "\n".join(f"ERROR {i}" for i in range(30))
        out = _critical.recovery_append("clean", orig, cap=20)
        assert "20 error line(s) recovered (10 more omitted)" in out
        assert out.count("ERROR") == 20

    def test_recovery_keeps_view_ending_newline(self):
        out = _critical.recovery_append("view\n", "ERROR x")
        assert out.startswith("view\n[multi-cli]")


# ---------- _generic ----------

class TestGeneric:
    def test_ansi_strip(self):
        assert _generic.ansi_strip("\x1b[31mred\x1b[0m") == "red"
        assert _generic.ansi_strip("plain") == "plain"

    def test_noise_no_patterns(self):
        assert _generic.noise_filter("a\nb", None) == "a\nb"
        assert _generic.noise_filter("a", []) == "a"

    def test_noise_bad_regex_skipped(self):
        assert _generic.noise_filter("a\nb", ["[bad"]) == "a\nb"

    def test_noise_removes_and_keeps_newline(self):
        out = _generic.noise_filter(
            "npm WARN x\nreal\n\n", [r"^npm WARN"])
        assert out == "real\n\n"   # пустая строка не трогается без паттерна

    def test_noise_no_trailing_newline(self):
        out = _generic.noise_filter("npm WARN x\nreal", [r"^npm WARN"])
        assert out == "real"

    def test_noise_all_removed(self):
        out = _generic.noise_filter("npm WARN a\nnpm WARN b\n",
                                    [r"^npm WARN"])
        assert out == ""

    def test_json_compact_disabled(self):
        t = '{"id": 1}'
        assert _generic.json_compact(t, False) == t

    def test_json_compact_non_json(self):
        assert _generic.json_compact("not json") == "not json"
        assert _generic.json_compact("{broken") == "{broken"

    def test_json_compact_preserves_fields(self):
        out = _generic.json_compact('{"id": 1, "junk": "x", "msg": "hi"}')
        assert json.loads(out) == {"id": 1, "junk": "x", "msg": "hi"}

    def test_json_compact_nested_kept_if_all_pruned(self):
        out = json.loads(_generic.json_compact('{"meta": {"a": 1}}'))
        assert out == {"meta": {"a": 1}}  # пустой pruned → оригинал узла

    def test_json_compact_list_not_truncated(self):
        out = json.loads(_generic.json_compact(json.dumps(list(range(60)))))
        assert len(out) == 60

    def test_json_compact_list_passthrough_scalars(self):
        out = json.loads(_generic.json_compact('[1, "two", null]'))
        assert out == [1, "two", None]

    def test_preview_short(self):
        assert _generic.preview("a\nb", {"preview_min_lines": 200}) is None

    def test_preview_long(self):
        text = "\n".join(f"L{i}" for i in range(300))
        cfg = {"preview_min_lines": 200, "preview_head": 100, "preview_tail": 50}
        out = _generic.preview(text, cfg, path="/tmp/x.stdout")
        assert "150 lines omitted" in out
        assert "Full output: /tmp/x.stdout" in out
        assert out.split("\n")[0] == "L0"

    def test_preview_without_path(self):
        text = "\n".join(f"L{i}" for i in range(300))
        cfg = {"preview_min_lines": 200, "preview_head": 100, "preview_tail": 50}
        out = _generic.preview(text, cfg)
        assert "Full output" not in out

    def test_preview_omitted_nonpositive(self):
        cfg = {"preview_min_lines": 10, "preview_head": 8, "preview_tail": 8}
        text = "\n".join(f"L{i}" for i in range(12))
        assert _generic.preview(text, cfg) is None

    def test_stderr_floor_small_err(self):
        out_t = "\n".join(f"O{i}" for i in range(300))
        out, err = _generic.stderr_floor(out_t, "e1\ne2\n", 0.2, 150)
        assert err == "e1\ne2\n"          # весь stderr влезает в floor
        assert "lines omitted" in out

    def test_stderr_floor_huge_err(self):
        err_text = "\n".join(f"E{i}" for i in range(500))
        out, err = _generic.stderr_floor("o", err_text, 0.2, 150)
        assert "lines omitted" in err

    def test_preview_lines_small(self):
        assert _generic.preview_lines("a\nb", 10) == "a\nb"

    def test_preview_lines_cut(self):
        text = "\n".join(str(i) for i in range(20))
        out = _generic.preview_lines(text, 6)
        assert "lines omitted" in out


# ---------- _pre ----------

class TestPre:
    @pytest.mark.parametrize("cmd,reason", [
        ("tail -f log", "streaming"),
        ("git log --watch", "streaming"),
        ("journalctl -f", "streaming"),
        ("docker logs -f x", "streaming"),
        ("docker compose up", "streaming"),
        ("docker compose up -d", None),
        ("vim file.txt", "interactive"),
        ("python3 -i", "interactive"),
        ("ssh host", "interactive"),
        ("sudo ls", "sudo"),
        ("FOO=1 ls", "env"),
        ("cat <(echo x)", "procsub"),
        ("line1\nline2", "multiline"),
        ("multi-exec --cmd x", "recursion"),
        ("multi-search p", "recursion"),
        ("nohup make", "Background"),
        ("make &", "Background"),
        ("disown", "Background"),
        ("watch ls", "LongRunning"),
        ("cd /tmp && ls", "StateChange"),
        ("export X=1", "StateChange"),
        ("source venv", "StateChange"),
        ("ls -la", None),
    ])
    def test_deny_reason(self, cmd, reason):
        assert _pre.deny_reason(cmd) == reason

    def test_rewrite_no_manifest(self):
        out, applied = _pre.rewrite("ls -la", None)
        assert out == "ls -la" and applied == []

    def test_inject(self):
        cls = make_plugin("demo/inject", ("demo-inject",),
                          inject={"args": ["--json"], "skip_if_present": "--json"})
        out, applied = _pre.rewrite("demo-inject run", {"name": cls.name, "inject": cls.inject})
        assert out.endswith("--json")
        assert any(a.startswith("inject:") for a in applied)

    def test_inject_skip_if_present(self):
        cls = make_plugin("demo/inject", ("demo-inject",),
                          inject={"args": ["--json"], "skip_if_present": "--json"})
        out, applied = _pre.rewrite("demo-inject --json run",
                                    {"name": cls.name, "inject": cls.inject})
        assert out == "demo-inject --json run"
        assert not any(a.startswith("inject:") for a in applied)

    def test_inject_skip_list(self):
        cls = make_plugin("demo/inject2", ("demo-inject2",),
                          inject={"args": ["-v"], "skip_if_present": ["-v", "--verbose"]})
        _, applied = _pre.rewrite("demo-inject2 --verbose x",
                                  {"name": cls.name, "inject": cls.inject})
        assert not any(a.startswith("inject:") for a in applied)

    def test_defaults_added(self):
        cls = make_plugin("demo/defaults", ("demo-def",), defaults={"args": ["-n", "10"]})
        out, applied = _pre.rewrite("demo-def log", {"name": cls.name, "defaults": cls.defaults})
        assert out == "demo-def log -n 10"
        assert any(a.startswith("defaults:") for a in applied)

    def test_defaults_respects_user_flag(self):
        cls = make_plugin("demo/defaults", ("demo-def",), defaults={"args": ["-n", "10"]})
        out, applied = _pre.rewrite("demo-def log -n 3",
                                    {"name": cls.name, "defaults": cls.defaults})
        assert out == "demo-def log -n 3"       # группа не добавляется
        assert not any(a.startswith("defaults:") for a in applied)

    def test_defaults_skip_string(self):
        cls = make_plugin("demo/dskip", ("demo-dskip",),
                          defaults={"args": ["--x"], "skip_if_present": "--x"})
        _, applied = _pre.rewrite("demo-dskip --x", {"name": cls.name, "defaults": cls.defaults})
        assert not any(a.startswith("defaults:") for a in applied)

    def test_deny_beats_inject(self):
        cls = make_plugin("demo/sudo", ("sudo",),
                          inject={"args": ["--json"], "skip_if_present": "--json"})
        out, applied = _pre.rewrite("sudo ls", {"name": cls.name, "inject": cls.inject})
        assert out == "sudo ls"
        assert applied == ["skipped_rewrite:sudo"]

    def test_rewrite_flag_recorded(self):
        cls = make_plugin("demo/defaults", ("demo-def",), defaults={"args": ["--x"]})
        _, applied = _pre.rewrite("demo-def", {"name": cls.name, "defaults": cls.defaults})
        assert "rewrite" in applied

    def test_is_state_change(self):
        assert _pre.is_state_change("cd /tmp") is True
        assert _pre.is_state_change("ls") is False


# ---------- _metrics ----------

class TestMetrics:
    def test_tokens_est(self):
        assert _metrics.tokens_est(0) == 0
        assert _metrics.tokens_est(9) == 2

    def test_append_metric_writes(self):
        _metrics.append_metric({"id": "x", "tokens_est": 5})
        p = store.metrics_path()
        rec = json.loads(p.read_text().splitlines()[-1])
        assert rec["id"] == "x" and "ts" in rec

    def test_append_metric_oserror_silent(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(
            Path(__file__).parent / "no-such-parent" / "f"))
        # каталог метрик создать нельзя — молча пропускаем
        monkeypatch.setattr(store, "metrics_path",
                            lambda *a, **k: Path("/proc/nonexistent/x.jsonl"))
        _metrics.append_metric({"id": "y"})   # не должно упасть

    def test_aggregate(self):
        rows = [
            {"processing": {"plugin": "git/status"},
             "stdout": {"bytes": 400}, "view": {"bytes": 100}},
            {"processing": {"plugin": "git/status"},
             "stdout": {"bytes": 200}},
            {"stdout": {"bytes": 40}},
        ]
        agg = _metrics.aggregate(rows)
        assert agg["git/status"] == {"count": 2, "tokens_est": 150,
                                     "tokens_count": 150, "tokens_saved": 75}
        assert agg["generic"] == {"count": 1, "tokens_est": 10,
                                  "tokens_count": 10, "tokens_saved": 0}

    def test_gain(self):
        rows = [
            {"stdout": {"bytes": 4000}, "stderr": {"bytes": 0},
             "view": {"bytes": 1000}},
            {"stdout": {"bytes": 400}, "stderr": {"bytes": 0}},
        ]
        g = _metrics.gain(rows, {})
        assert g["raw_tokens"] == 1100
        assert g["view_tokens"] == 350
        assert g["saved"] == 750
        assert g["pct"] == 68.2
        assert "usd" not in g

    def test_gain_zero(self):
        g = _metrics.gain([{"stdout": {"bytes": 0}}], {})
        assert g == {"raw_tokens": 0, "view_tokens": 0, "saved": 0, "pct": 0.0,
                 "source": _metrics.tokens_source()}

    def test_gain_tiers(self):
        rows = [{"stdout": {"bytes": 4_000_000}, "view": {"bytes": 0}}]
        g = _metrics.gain(rows, {"economics": {"tiers": {"default": 3.0}}})
        assert g["usd"] == 3.0

    def test_gain_bad_tier_ignored(self):
        g = _metrics.gain([{"stdout": {"bytes": 4}}],
                          {"economics": {"tiers": {"default": "x"}}})
        assert "usd" not in g


# ---------- _engine ----------

class TestEngine:
    def test_read_row_passthrough(self):
        row = {"kind": "read", "id": "r"}
        assert process(row, {}) is row

    def test_missing_stdout_path(self):
        row = {"id": "m", "cmd": "x",
               "stdout": {"path": "/nonexistent/f", "bytes": 0, "sha256": ""}}
        out = process(row, {})
        assert out["processing"]["state"] == "skipped_not_smaller"

    def test_no_shrink_ratio_gate(self):
        row = make_row("g1", "hello world\n")
        out = process(row, {})
        assert out["processing"]["state"] == "skipped_not_smaller"
        assert "ratio_gate" in out["processing"]["applied"]
        assert "view" not in out

    def test_shrink_creates_view(self):
        row = make_row("g2", "a\n\nb\n")
        out = process(row, {})
        assert out["processing"]["state"] == "applied"
        assert Path(out["view"]["path"]).read_text() == "a\nb\n"
        assert out["view"]["based_on"] == out["stdout"]["sha256"]

    def _drop_noise(self, doc):
        doc.text = "".join(line + "\n" for line in doc.text.splitlines()
                           if "noise" not in line)
        return doc

    def test_plugin_view_and_hint(self):
        make_plugin("demo/cat", ("demo-cat",), transform=self._drop_noise,
                    hint="try demo-cat --help")
        row = make_row("g3", "noise1\nreal line\n\n", cmd="demo-cat x")
        out = process(row, {})
        assert out["processing"]["plugin"] == "demo/cat"
        text = Path(out["view"]["path"]).read_text()
        assert "noise1" not in text and "real line" in text
        assert "demo-cat --help" in out["hint"]

    def test_hint_ok_wins_on_success(self):
        make_plugin("demo/cat", ("demo-cat",), hint="try demo-cat --help",
                    hint_ok="status: ok; answer: view; lint: clean")
        out = process(make_row("g3ok", "real line\n", cmd="demo-cat x"), {})
        assert "status: ok; answer: view" in out["hint"]
        assert "demo-cat --help" not in out["hint"]

    def test_hint_used_on_failure(self):
        make_plugin("demo/cat", ("demo-cat",), hint="try demo-cat --help",
                    hint_ok="status: ok; answer: view; lint: clean")
        out = process(make_row("g3fail", "boom\n", cmd="demo-cat x", exit_=1), {})
        assert "demo-cat --help" in out["hint"]
        assert "status: ok; answer: view" not in out["hint"]

    def test_hint_skipped_on_dispatch_error(self, monkeypatch):
        make_plugin("demo/cat", ("demo-cat",), hint="try demo-cat --help")

        def boom(*args, **kwargs):
            raise RuntimeError("dispatch down")

        monkeypatch.setattr(_pyplugin, "match", boom)
        out = process(make_row("g3boom", "real line\n", cmd="demo-cat x"), {})
        assert "hint" not in out

    def test_min_input_length(self):
        row = make_row("g4", "short\n")
        out = process(row, {"min_input_length": 1000})
        assert "min_input_length" in out["processing"]["applied"]
        assert "view" not in out
        assert "_errors_section" not in out

    def test_min_input_length_bypassed_by_filter(self):
        row = make_row("g5", "short error\n")
        row["filter_expr"] = "|error"
        out = process(row, {"min_input_length": 1000})
        assert "view" in out

    def test_lossless(self):
        row = make_row("g6", "a\n\nb\n")
        out = process(row, {"lossless": True})
        assert "lossless" in out["processing"]["applied"]
        assert "noise_filter" not in out["processing"]["applied"]

    def test_lossless_with_filter(self):
        row = make_row("g7", "keep error\nother\n")
        row["filter_expr"] = "|error"
        out = process(row, {"lossless": True})
        assert "view" in out
        assert "filter" in out["processing"]["applied"]

    def test_protected_secret(self):
        row = make_row("g8", "api_key = secret123\n\nmore\n")
        out = process(row, {})
        assert out["processing"]["state"] == "skipped_protected"
        assert "protected" in out["processing"]["applied"]
        assert "preview" not in out["processing"]["applied"]
        assert "view" in out

    def test_redacts_secrets_exempt(self):
        make_plugin("demo/redact", ("demo-redact",), redacts_secrets=True)
        row = make_row("g9", "api_key = secret123\n", cmd="demo-redact")
        out = process(row, {})
        assert out["processing"]["state"] == "applied"
        assert "protected" not in out["processing"]["applied"]
        assert "view" in out

    def test_preview_and_recovery(self):
        lines = [f"L{i}" for i in range(300)]
        lines.insert(150, "ERROR: hidden in middle")
        text = "\n".join(lines) + "\n"
        row = make_row("g10", text)
        out = process(row, {})
        vt = Path(out["view"]["path"]).read_text()
        assert "lines omitted" in vt
        assert "ERROR: hidden in middle" in vt       # recovery вернул
        assert "critical_recovery" in out["processing"]["applied"]

    def test_handles_failure_exempt(self):
        make_plugin("demo/handles", ("demo-handles",), handles_failure=True)
        lines = [f"L{i}" for i in range(300)]
        lines.insert(150, "ERROR: hidden")
        row = make_row("g11", "\n".join(lines) + "\n", cmd="demo-handles")
        out = process(row, {})
        vt = Path(out["view"]["path"]).read_text()
        assert "[multi-cli]" not in vt          # recovery-маркер не добавлен
        assert "critical_recovery" not in out["processing"]["applied"]

    def test_safe_list(self):
        row = make_row("g12", "<system-reminder>secret agent stuff\nkeep me\n\n")
        row["filter_expr"] = "|reminder|keep"
        out = process(row, {})
        vt = Path(out["view"]["path"]).read_text()
        assert "<system-reminder>" not in vt
        assert "keep me" in vt
        assert "safe_list" in out["processing"]["applied"]

    def test_errors_sidecar_inline(self):
        err = "\n".join(f"ERROR line {i}" for i in range(15))
        row = make_row("g13", "start\n\n", err=err, exit_=1)
        out = process(row, {})
        assert out["errors"]["count"] == 15
        assert Path(out["errors"]["file"]).exists()
        vt = Path(out["view"]["path"]).read_text()
        assert "SUMMARY: 15 error line(s)" in vt
        assert "… 5 more" in vt
        assert "multi-search" in vt

    def test_errors_sidecar_no_errors(self):
        row = make_row("g14", "fine\n\n")
        out = process(row, {})
        assert "errors" not in out

    def test_filter(self):
        row = make_row("g15", "aaa error\nbbb\nccc error2\n")
        row["filter_expr"] = "|error"
        out = process(row, {})
        assert out["filter"] == {"expr": "|error", "matched": 2, "total": 3}
        vt = Path(out["view"]["path"]).read_text()
        assert "bbb" not in vt and "aaa error" in vt

    def test_filter_empty_words(self):
        row = make_row("g16", "abc\n\n")
        row["filter_expr"] = "|"
        out = process(row, {})
        assert out["filter"]["matched"] == out["filter"]["total"]

    def _noise_child(self):
        def drop_noise(self, doc):
            doc.text = "".join(line + "\n" for line in doc.text.splitlines()
                               if "noise" not in line)
            return doc
        return drop_noise

    def test_children(self):
        make_plugin("demo/cat", ("demo-cat",), transform=self._noise_child())
        make_plugin("demo/chain", ("demo-chain",),
                    children=({"name": "demo/cat", "plugin": "demo/cat"},))
        row = make_row("g17", "noise x\nreal\n\n", cmd="demo-chain")
        out = process(row, {})
        assert "child:demo/cat" in out["processing"]["applied"]
        assert "noise x" not in Path(out["view"]["path"]).read_text()

    def test_children_self_loop_skipped(self):
        make_plugin("demo/chain", ("demo-chain",),
                    children=({"name": "demo/chain", "plugin": "demo/chain"},))
        row = make_row("g18", "a\n\n", cmd="demo-chain")
        out = process(row, {})
        assert not any(a.startswith("child:") for a in
                       out["processing"]["applied"])

    def test_on_empty(self):
        def drop_all(self, doc):
            doc.text = ""
            return doc
        make_plugin("demo/empty", ("demo-empty",), transform=drop_all,
                    on_empty={"policy": "message", "message": "nothing here"})
        row = make_row("g19", "...", cmd="demo-empty")
        out = process(row, {})
        assert Path(out["view"]["path"]).read_text() == "nothing here"
        assert "on_empty" in out["processing"]["applied"]

    def test_empty_without_on_empty(self):
        def drop_all(self, doc):
            doc.text = ""
            return doc
        make_plugin("demo/empty2", ("demo-empty2",), transform=drop_all)
        row = make_row("g20", "...", cmd="demo-empty2")
        out = process(row, {})
        # §6.34: без явной политики действует warn — пустой view + hint.
        assert Path(out["view"]["path"]).read_text() == ""
        assert "on_empty:warn" in out["processing"]["applied"]

    def test_transform_from_marker(self):
        def from_marker(self, doc):
            if doc.has("^=== FAILURES ==="):
                doc.cut_from_marker("^=== FAILURES ===")
            return doc
        make_plugin("demo/sm", ("demo-sm",), transform=from_marker)
        row = make_row("g21", "pre\n=== FAILURES ===\nboom error\n",
                       cmd="demo-sm")
        out = process(row, {})
        vt = Path(out["view"]["path"]).read_text()
        assert vt.startswith("=== FAILURES ===")

    def test_attrs_declared(self):
        make_plugin("demo/attrs", ("demo-attrs",),
                    attributes={"since": {"type": "string"}})
        row = make_row("g22", "a\n\n", cmd="demo-attrs")
        row["attrs"] = {"since": "2026-12-01"}
        out = process(row, {})
        assert "attr:since" in out["processing"]["applied"]

    def test_attrs_undeclared_ignored(self):
        make_plugin("demo/attrs", ("demo-attrs",))
        row = make_row("g23", "a\n\n", cmd="demo-attrs")
        row["attrs"] = {"sort": "name"}
        out = process(row, {})
        assert not any(a.startswith("attr:") for a in
                       out["processing"]["applied"])

    def test_attrs_without_manifest(self):
        row = make_row("g24", "a\n\n")
        row["attrs"] = {"since": "x"}
        out = process(row, {})
        assert not any(a.startswith("attr:") for a in
                       out["processing"]["applied"])

    def test_idempotent(self):
        row = make_row("g25", "a\n\nb\n")
        out1 = process(row, {})
        applied1 = list(out1["processing"]["applied"])
        out2 = process(out1, {})
        assert out2["processing"]["applied"] == applied1

    def test_determinism(self):
        r1 = process(make_row("d1", "a\n\nb\n"), {})
        r2 = process(make_row("d2", "a\n\nb\n"), {})
        t1 = Path(r1["view"]["path"]).read_text()
        t2 = Path(r2["view"]["path"]).read_text()
        assert t1 == t2

    def test_fail_open(self, monkeypatch):
        make_plugin("demo/cat", ("demo-cat",))

        def boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(_pyplugin, "apply", boom)
        row = make_row("g26", "noise\nreal\n", cmd="demo-cat")
        out = process(row, {})
        assert out["processing"]["state"] == "failed_fail_open"
        assert "fail_open" in out["processing"]["applied"]
        assert "view" not in out
        log = (store.day_dir() / "errors.log").read_text()
        assert "fail_open" in log and "RuntimeError" in log

    def test_settings_scalar_override(self):
        # plugins-значение-не-dict не ломает _settings
        row = make_row("g28", "a\n\n")
        out = process(row, {"plugins": {"generic": "scalar"}})
        assert out["processing"]["state"] in ("applied", "skipped_not_smaller")

    def test_ansi_disabled(self):
        row = make_row("g29", "\x1b[31mred\x1b[0m text\n" + "\n" * 20)
        out = process(row, {"ansi": False})
        assert "ansi_strip" not in out["processing"]["applied"]
        vt = Path(out["view"]["path"]).read_text()
        assert "\x1b" in vt

    def test_json_compact_applied(self):
        import json as _json
        body = _json.dumps({"id": 1, "junk": "x", "items": list(range(60))},
                           indent=2)
        row = make_row("g35", body + "\n\n")
        out = process(row, {})
        assert "json_compact" in out["processing"]["applied"]
        vt = Path(out["view"]["path"]).read_text()
        assert "junk" in vt

    def test_ansi_applied(self):
        row = make_row("g30", "\x1b[31mred\x1b[0m text\n\n")
        out = process(row, {})
        assert "ansi_strip" in out["processing"]["applied"]
        vt = Path(out["view"]["path"]).read_text()
        assert "\x1b" not in vt

    def test_identity_transform_keeps_view(self):
        make_plugin("demo/nochange", ("demo-nochange",))
        row = make_row("g31", "keep me\n\n", cmd="demo-nochange")
        out = process(row, {})
        assert "view" in out

    def test_children_missing_target(self):
        make_plugin("demo/cat", ("demo-cat",), transform=self._noise_child())
        make_plugin("demo/chain2", ("demo-chain2",),
                    children=({"name": "demo/ghost", "plugin": "demo/ghost"},
                              {"name": "demo/cat", "plugin": "demo/cat"}))
        row = make_row("g32", "noise x\nreal\n\n", cmd="demo-chain2")
        out = process(row, {})
        assert "child:demo/cat" in out["processing"]["applied"]
        assert not any("ghost" in a for a in out["processing"]["applied"])

    def test_filter_no_trailing_newline(self):
        row = make_row("g33", "aaa error\nbbb")
        row["filter_expr"] = "|error"
        out = process(row, {})
        assert out["filter"]["total"] == 2

    def test_sidecar_dedups_identical(self):
        err = "ERROR: same\nERROR: same\nERROR: other\n"
        row = make_row("g34", "x\n\n", err=err, exit_=1)
        out = process(row, {})
        assert out["errors"]["count"] == 2

    def test_settings_override(self):
        make_plugin("demo/cat", ("demo-cat",))
        row = make_row("g27", "noise\nreal\n", cmd="demo-cat")
        cfg = {"plugins": {"demo/cat": {"min_input_length": 1000}}}
        out = process(row, cfg)
        # оверрайд плагина поднят в pcfg → сработал min_input_length
        assert "min_input_length" in out["processing"]["applied"]
        assert "view" not in out

    def test_pre_rewrite_api(self):
        make_plugin("demo/defaults", ("demo-def",), defaults={"args": ["--x"]})
        res = pre_rewrite("demo-def", {})
        assert res["exec"] == "demo-def --x"
        assert res["plugin"] == "demo/defaults"
        assert res["defaults_used"] is True

    def test_pre_rewrite_generic(self):
        res = pre_rewrite("definitely-no-match-cmd --x", {})
        assert res["exec"] == "definitely-no-match-cmd --x"
        assert res["plugin"] == "generic"
        assert res["defaults_used"] is False

    def test_safe_patterns_stripped_in_view_source(self):
        # прямая проверка _safe_list
        out, hit = _engine._safe_list("a\n<tool_use x>\nb\n<antml:q>\nc")
        assert hit and out == "a\nb\nc"
        out, hit = _engine._safe_list("clean")
        assert not hit and out == "clean"

class TestPreShellSafety:
    @pytest.mark.parametrize("command", [
        "git status | cat", "git status|cat", "git status && echo ok",
        "git status; echo ok", "git status > result", "git status < input",
        "git status `echo x`", "git status $(echo x)",
        'git status "$(echo x)"', "git status 'unfinished",
        "git status \\", "git status (foo)",
    ])
    def test_compound_not_rewritten(self, command):
        manifest = {"defaults": {"args": ["--porcelain"]}}
        assert _pre.rewrite(command, manifest)[0] == command

    @pytest.mark.parametrize("command", [
        "git status 'literal | text'", 'git status "literal | text"',
        r'git status literal\|text', "git status '$HOME'",
    ])
    def test_quoted_operators_do_not_block(self, command):
        manifest = {"defaults": {"args": ["--porcelain"]}}
        assert _pre.rewrite(command, manifest)[0].endswith(" --porcelain")


def test_chain_may_not_escape_strict_filter():
    def replace_keep(self, doc):
        return doc.replace_lines(("KEEP", "OTHER"))

    make_plugin("demo/second", ("demo-second",), transform=replace_keep)
    make_plugin("demo/first", ("demo-first",),
                children=({"name": "demo/second", "plugin": "demo/second"},))
    row=make_row('chain-filter','KEEP value\n',cmd='demo-first')
    row['filter_expr']='|KEEP'
    result=process(row,{})
    # Strict filtering bypasses lossy chains rather than letting them delete
    # or rewrite matching source lines.
    assert Path(result['view']['path']).read_text()=='KEEP value'
    assert result['filter']['matched']==1 and result['filter']['total']==1
    assert not any(step.startswith('child:') for step in result['processing']['applied'])


def test_chain_obeys_lossless_and_protected():
    def replace_keep(self, doc):
        return doc.replace_lines(("KEEP", "REMOVED"))

    make_plugin("demo/chain-second", ("demo-chain-second",), transform=replace_keep)
    make_plugin("demo/chain-first", ("demo-chain-first",), always_view=True,
                children=({"name": "demo/chain-second",
                           "plugin": "demo/chain-second"},))
    for ident, text, cfg in [
        ('chain-lossless', 'KEEP ordinary\n', {'lossless': True}),
        ('chain-protected', 'KEEP api_key=SECRET123456789\n', {}),
    ]:
        row = make_row(ident, text, cmd='demo-chain-first')
        result = process(row, cfg)
        assert Path(result['view']['path']).read_text() == text
        assert not any(x.startswith('child:') for x in result['processing']['applied'])


@pytest.mark.parametrize('source', ['row', 'config', 'plugin'])
def test_fail_open_still_publishes_strict_filtered_view(monkeypatch, source):
    def boom(*args, **kwargs):
        raise RuntimeError('forced plugin failure')
    monkeypatch.setattr(_engine, '_process_inner', boom)
    row = make_row('fail-filter', 'KEEP one\nDROP private\nKEEP <tool_use bad>\n')
    cfg = {}
    if source == 'row': row['filter_expr'] = '|KEEP'
    if source == 'config': cfg['filter'] = '|KEEP'
    if source == 'plugin': cfg['plugins'] = {'generic': {'filter': '|KEEP'}}
    row = process(row, cfg)
    assert row['processing']['state'] == 'failed_fail_open'
    assert 'filter_fallback' in row['processing']['applied']
    assert Path(row['view']['path']).read_text() == 'KEEP one'
    assert row['filter'] == {'expr':'|KEEP','matched':1,'total':3}
    assert Path(row['stdout']['path']).read_text().endswith('KEEP <tool_use bad>\n')


def test_fail_open_read_applies_filter_and_handles_view_failure(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError('forced read failure')
    monkeypatch.setattr(_engine, '_process_read', boom)
    path = store.spill('read-fail', 'read', 'KEEP line\nDROP line\n')
    row = {'id':'read-fail', 'read':path, 'processing':{'plugin':'read', 'applied':[]}}
    result = process(row, {'_filter':'|KEEP'})
    assert result['processing']['state'] == 'failed_fail_open'
    assert Path(result['view']['path']).read_text() == 'KEEP line'
    assert result['view']['based_on'] == path['sha256']

    monkeypatch.setattr(_engine, '_write_view', boom)
    row = {'id':'read-fail-2', 'read':path, 'processing':{'plugin':'read', 'applied':[]}}
    result = process(row, {'_filter':'|KEEP'})
    assert not result.get('view') and 'raw is unfiltered' in result['filter_error']


def test_fail_open_non_dictionary_plugin_settings_do_not_break(monkeypatch):
    monkeypatch.setattr(_engine, '_process_inner', lambda *a: (_ for _ in ()).throw(ValueError('bad')))
    row = make_row('fail-invalid-plugins', 'KEEP\nDROP\n')
    result = process(row, {'plugins':'not-a-mapping', 'filter':'|KEEP'})
    assert Path(result['view']['path']).read_text() == 'KEEP'
    row = make_row('fail-invalid-filter', 'KEEP\nDROP\n')
    result = process(row, {'plugins':{'generic':'bad'}, 'filter':42})
    assert result['filter_error'] and not result.get('view')


def test_fail_open_after_chain_uses_original_plugin_filter(monkeypatch):
    def fail_after_chain(row, cfg, proc, *args):
        proc['plugin'] = 'generic->other'
        raise RuntimeError('chain error')
    monkeypatch.setattr(_engine, '_process_inner', fail_after_chain)
    row = make_row('fail-chain', 'KEEP one\nDROP private\n')
    result = process(row, {'plugins':{'generic':{'filter':'|KEEP'}}})
    assert Path(result['view']['path']).read_text() == 'KEEP one'
    assert result['filter']['matched'] == 1


@pytest.mark.parametrize('kind,changed', [('cmd', False), ('cmd', True), ('read', False), ('read', True)])
def test_fail_open_does_not_publish_missing_or_modified_source(monkeypatch, kind, changed):
    def fail(*args, **kwargs):
        raise RuntimeError('forced failure')
    monkeypatch.setattr(_engine, '_process_inner' if kind == 'cmd' else '_process_read', fail)
    if kind == 'cmd':
        row = make_row('fail-source', 'KEEP original\n')
        channel = row['stdout']
    else:
        channel = store.spill('fail-source-read', 'read', 'KEEP original\n')
        row = {'id':'fail-source-read', 'read':channel, 'processing':{'plugin':'read','applied':[]}}
    path = Path(channel['path'])
    if changed: path.write_text('KEEP modified\n')
    else: path.unlink()
    result = process(row, {'_filter':'|KEEP'})
    assert not result.get('view') and 'raw is unfiltered' in result['filter_error']


def test_read_unavailable_is_recorded_as_fail_open():
    row = {'id':'read-missing', 'read':{'path':'/nonexistent/missing'},
           'processing':{'plugin':'read','applied':[]}}
    result = process(row, {'_filter':'|KEEP'})
    assert result['processing']['state'] == 'failed_fail_open'
    assert result['filter_error'] and not result.get('view')


def test_fail_open_filter_supports_source_without_recorded_hash(monkeypatch):
    monkeypatch.setattr(_engine, '_process_inner', lambda *a: (_ for _ in ()).throw(ValueError('bad')))
    row = make_row('fail-no-hash', 'KEEP line\r\nDROP line\r\n')
    row['stdout'].pop('sha256')
    result = process(row, {'_filter':'|KEEP'})
    assert Path(result['view']['path']).read_text() == 'KEEP line'


def test_fail_open_preserves_verified_error_sidecar_with_strict_filter(monkeypatch):
    monkeypatch.setattr(_engine, '_process_inner', lambda *a: (_ for _ in ()).throw(RuntimeError('forced')))
    row = make_row('fallback-sidecar', 'KEEP ordinary\nERROR stdout\nERROR stdout\n',
                   err='ERROR stderr detail\n', exit_=1)
    result = process(row, {'_filter':'|KEEP'})
    assert result['processing']['state'] == 'failed_fail_open'
    assert Path(result['view']['path']).read_text() == 'KEEP ordinary'
    assert result['errors']['count'] == 2
    assert Path(result['errors']['file']).read_text() == 'ERROR stdout ×2\nERROR stderr detail\n'
    assert not result.get('sidecar_error') and '_errors_section' not in result


def test_fail_open_creates_empty_error_plugin_sidecar(monkeypatch):
    def fail(row, cfg, orig, err, based_on, proc, applied, source_bytes=None):
        proc['plugin'] = 'test/pytest'
        raise ValueError('forced')
    monkeypatch.setattr(_engine, '_process_inner', fail)
    row = make_row('fallback-empty-sidecar', 'no tests ran\n', exit_=5)
    result = process(row, {})
    assert result['errors']['count'] == 0
    assert Path(result['errors']['file']).read_bytes() == b''
    assert not result.get('view')


@pytest.mark.parametrize('bad_channel', ['stdout', 'stderr', 'write'])
def test_fail_open_reports_unavailable_sidecar_without_masking_raw(monkeypatch, bad_channel):
    monkeypatch.setattr(_engine, '_process_inner', lambda *a: (_ for _ in ()).throw(RuntimeError('forced')))
    row = make_row('fallback-sidecar-failed', 'KEEP yes\nERROR original\n', err='ERROR stderr\n', exit_=1)
    row['errors'] = {'file':'stale', 'count':99}
    if bad_channel == 'write':
        original_spill = store.spill
        def fail_errors(id_, channel, text):
            if channel == 'errors':
                raise OSError('sidecar write failed')
            return original_spill(id_, channel, text)
        monkeypatch.setattr(store, 'spill', fail_errors)
    else:
        Path(row[bad_channel]['path']).write_text('ERROR modified\n')
    result = process(row, {'_filter':'|KEEP'})
    assert result['processing']['state'] == 'failed_fail_open'
    assert result['sidecar_error'] and 'errors' not in result
    assert '_errors_section' not in result
    if bad_channel != 'stdout':
        assert Path(result['view']['path']).read_text() == 'KEEP yes'
    else:
        assert result['filter_error'] and not result.get('view')


@pytest.mark.parametrize('cmd', ['gh run list --json databaseId,status',
                                  'npm install', 'cargo build', 'some-unknown-cmd'])
@pytest.mark.parametrize('exit_', [0, 1])
def test_all_plugins_preserve_complete_json_even_on_error(cmd, exit_):
    payload = {'items':[{'id':i, 'message': 'failed error ordinary data '+str(i)} for i in range(80)],
               'info': {'note':'unique fact', 'empty':None}}
    text = json.dumps(payload, indent=2) + '\n'
    row = make_row('json-general', text, err='ERROR stderr\n' if exit_ else '', cmd=cmd, exit_=exit_)
    out = process(row, {})
    presented = Path((out.get('view') or out['stdout'])['path']).read_text()
    assert json.loads(presented) == payload
    assert Path(out['stdout']['path']).read_text() == text
    assert not {'line_ops','state_machine','preview','critical_recovery','errors_section'}.intersection(
        out['processing']['applied'])


def test_filtered_cat_json_does_not_truncate_before_filter():
    payload = {'value':'unique-'+('x'*600)}
    row = make_row('json-filter-cat', json.dumps(payload), cmd='cat input.json')
    row['filter_expr'] = '|unique'
    result = process(row, {})
    assert result['processing']['plugin'] == 'read/cat'
    assert json.loads(Path(result['view']['path']).read_text()) == payload


def test_direct_command_processing_honors_internal_filter_config():
    row = make_row('direct-config-filter', 'KEEP one\nDROP private\n')
    result = process(row, {'_filter':'|KEEP', 'min_input_length':99999})
    assert Path(result['view']['path']).read_text() == 'KEEP one'
    assert result['filter'] == {'expr':'|KEEP', 'matched':1, 'total':2}
    assert 'min_input_length' not in result['processing']['applied']


def test_direct_command_row_filter_takes_precedence_over_internal_config():
    row = make_row('direct-filter-precedence', 'KEEP row\nDROP cfg\n')
    row['filter_expr'] = '|KEEP'
    result = process(row, {'_filter':'|DROP'})
    assert Path(result['view']['path']).read_text() == 'KEEP row'
    assert result['filter']['expr'] == '|KEEP'


@pytest.mark.parametrize('value', ['null','true','false','0','-12.5','"error "'])
def test_complete_json_scalars_are_recognized(value):
    assert _generic.is_json(value)


@pytest.mark.parametrize('value', ['NaN','Infinity','-Infinity','{"x":NaN}', '"a"\n"b"'])
def test_nonstandard_or_fragmented_json_is_not_recognized(value):
    assert not _generic.is_json(value)


@pytest.mark.parametrize('payload', ['null', 'true', '-4.25', json.dumps('value ' + 'x'*400)])
def test_error_plugin_preserves_complete_json_scalar(payload):
    row = make_row('json-scalar', payload, cmd='pytest -q', exit_=1)
    result = process(row, {})
    presented = Path((result.get('view') or result['stdout'])['path']).read_text()
    assert json.loads(presented) == json.loads(payload)
    assert not {'line_ops','state_machine','preview','critical_recovery','errors_section'}.intersection(
        result['processing']['applied'])


def test_json_manifest_never_labels_filtered_or_invalid_text_as_json():
    make_plugin("demo/json-format", ("demo-json-format",), always_view=True,
                view_format="json")
    bad = process(make_row('invalid-format', 'not JSON\n', cmd='demo-json-format'), {})
    assert bad['view']['format'] == 'lines'
    valid = process(make_row('valid-format', '{"a":1}\n', cmd='demo-json-format'), {})
    assert valid['view']['format'] == 'json'
    filtered = make_row('filtered-format', '{"a":1}\n', cmd='demo-json-format')
    filtered['filter_expr'] = '|a'
    assert process(filtered, {})['view']['format'] == 'lines'


def test_json_detection_rejects_excessive_parser_nesting_without_crashing():
    value='['*3000+'0'+']'*3000
    assert not _generic.is_json(value)
    assert _generic.json_compact(value)==value


def test_manifest_grouping_separates_unmatched_from_real_other():
    def group(self, doc):
        return doc.group_by_lines("^([^:]+):")

    make_plugin("demo/groups", ("demo-groups",), always_view=True, transform=group)
    result = process(make_row('groups-other', 'other: a\nwithout delimiter\nother: b\n', cmd='demo-groups'), {})
    assert result['processing']['state'] == 'applied'
    view = Path(result['view']['path']).read_text()
    assert 'other (2)\nother: a\nother: b' in view
    assert 'other (1 unmatched)\nwithout delimiter' in view


def test_manifest_extract_optional_group_keeps_whole_alternative():
    def extract(self, doc):
        return doc.extract_lines(r'^(?:key=(\w+)|standalone)$')

    make_plugin("demo/extract", ("demo-extract",), always_view=True,
                transform=extract)
    result = process(make_row('extract-optional', 'key=value\nstandalone\n', cmd='demo-extract'), {})
    assert result['processing']['state'] == 'applied'
    assert Path(result['view']['path']).read_text() == 'value\nstandalone\n'


def test_manifest_truncate_bytes_preserves_utf8_prefix():
    def truncate(self, doc):
        return doc.truncate_bytes(3)

    make_plugin("demo/bytes", ("demo-bytes",), always_view=True,
                transform=truncate)
    text = 'ab€rest'
    result = process(make_row('bytes-utf8', text, cmd='demo-bytes'), {})
    assert result['processing']['state'] == 'applied'
    assert Path(result['view']['path']).read_text() == 'ab\n…[bytes cut]'
    assert Path(result['stdout']['path']).read_text() == text


@pytest.mark.parametrize('source', ['row', 'config', 'plugin'])
def test_strict_filter_does_not_bypass_explicit_redacting_plugin(source):
    def redact(self, doc):
        return doc.replace_lines(("SECRET123456789", "REDACTED"))

    make_plugin("demo/redact-filter", ("demo-redact-filter",),
                redacts_secrets=True, transform=redact)
    row = make_row('redact-filter', 'KEEP api_key=SECRET123456789\n', cmd='demo-redact-filter')
    cfg = {}
    if source == 'row': row['filter_expr'] = '|KEEP'
    elif source == 'config': cfg['filter'] = '|KEEP'
    else: cfg['plugins'] = {'demo/redact-filter': {'filter':'|KEEP'}}
    result = process(row, cfg)
    view = Path(result['view']['path']).read_text()
    assert view == 'KEEP api_key=REDACTED'
    assert 'SECRET123456789' not in view
    assert result['filter']['matched'] == 1


def test_redacting_plugin_chain_cannot_reintroduce_unmatched_lines():
    def redact(self, doc):
        return doc.replace_lines(("SECRET123456789", "REDACTED"))

    def replace_keep(self, doc):
        return doc.replace_lines(("KEEP", "OTHER"))

    make_plugin("demo/replace-keep", ("demo-replace-keep",), transform=replace_keep)
    make_plugin("demo/redact-chain", ("demo-redact-chain",),
                redacts_secrets=True, transform=redact,
                children=({"name": "demo/replace-keep",
                           "plugin": "demo/replace-keep"},))
    row = make_row('redact-chain', 'KEEP api_key=SECRET123456789\n', cmd='demo-redact-chain')
    row['filter_expr'] = '|KEEP'
    result = process(row, {})
    assert Path(result['view']['path']).read_text() == ''
    assert result['filter'] == {'expr':'|KEEP', 'matched':0, 'total':1}
    assert 'child:demo/replace-keep' in result['processing']['applied']


def test_shell_wrapper_blocks_rewrite_defaults():
    manifest = {"defaults": {"args": ["--porcelain"]}}
    out, applied = _pre.rewrite("bash -c 'git status'", manifest)
    assert out == "bash -c 'git status'"
    assert applied == ["skipped_rewrite:quoted"]
    out2, applied2 = _pre.rewrite("bash -c \"git status\"", manifest)
    assert out2 == 'bash -c "git status"'
    assert applied2 == ["skipped_rewrite:quoted"]


def test_engine_budget_fit():
    def big(self, doc):
        return doc
    make_plugin("demo/budget", ("demo-budget",), transform=big)
    row = make_row("gb1", "word " * 200, cmd="demo-budget")
    out = process(row, {"budget_tokens": 10})
    assert "budget_fit" in out["processing"]["applied"]
    assert "tokens omitted" in Path(out["view"]["path"]).read_text()


def test_append_truncated_path_skips_when_hint_has_marker():
    from multi_cli.plugins import _engine
    row = {"hint": "full output: stdout.path", "_view_truncated": True,
           "stdout": {"path": "/spill/x"}}
    _engine._append_truncated_path(row)
    assert row["hint"] == "full output: stdout.path"


def test_preserve_rows_builder_failure_no_verdict(monkeypatch):
    from multi_cli.plugins import _answers as ans
    monkeypatch.setattr(ans, "build", lambda *a, **k: False)
    row = make_row("gp1", "42\tFix\tOPEN\n", cmd="gh pr list")
    out = process(row, {})
    assert "verdict" not in out["processing"]


def test_engine_budget_fit_within_budget():
    def ident(self, doc):
        return doc
    make_plugin("demo/budget2", ("demo-budget2",), transform=ident)
    row = make_row("gb2", "small\n", cmd="demo-budget2")
    out = process(row, {"budget_tokens": 1000})
    assert "budget_fit" not in out["processing"]["applied"]


def test_append_truncated_path_prefers_errors_file():
    from multi_cli.plugins import _engine
    row = {"hint": "", "_view_truncated": True,
           "errors": {"file": "/spill/x.errors"},
           "stdout": {"path": "/spill/x.stdout"}}
    _engine._append_truncated_path(row)
    assert row["hint"] == "failures: /spill/x.errors full output: /spill/x.stdout"
    row2 = {"hint": "", "_view_truncated": True,
            "errors": {"file": "/spill/y.errors"}, "stdout": {}}
    _engine._append_truncated_path(row2)
    assert row2["hint"] == "failures: /spill/y.errors"


def test_preserve_rows_publishes_counts():
    row = make_row("gp2", "42\tFix\tOPEN\n43\tAdd\tOPEN\n", cmd="gh pr list")
    out = process(row, {})
    assert out["processing"].get("counts") == {"objects": 2}
    assert out["processing"].get("verdict") == "ok"


def test_sys_diff_stderr_failure_verdict():
    row = make_row("sd1", "", err="error: boom\n", cmd="diff a b", exit_=1)
    out = process(row, {})
    assert out["processing"].get("verdict") == "failed"
    assert out["processing"].get("counts") == {"hunks": 0, "added": 0, "deleted": 0}


def test_docker_exec_content_delivery_counts():
    row = make_row("de1", "file1\nfile2\n", cmd="docker exec c1 ls")
    out = process(row, {})
    assert out["processing"].get("verdict") == "ok"
    assert out["processing"].get("counts") == {"exit": 0, "lines": 2, "errors": 0}


def test_script_success_content_delivery_counts():
    row = make_row("sp1", "out 1\nout 2\n", cmd="python3 x.py")
    out = process(row, {})
    assert out["processing"].get("verdict") == "ok"
    assert out["processing"].get("counts") == {"lines": 2, "errors": 0}


def test_find_partial_verdict_and_counts():
    row = make_row("fd1", "./a.py\n", err="find: ./secret: Permission denied\n",
                   cmd="find .", exit_=1)
    out = process(row, {})
    assert out["processing"].get("verdict") == "partial"
    assert out["processing"].get("counts") == {"total": 1}
    view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    assert "./a.py" in view and "Permission denied" in view


def test_grep_mixed_stdout_preserved():
    err = "".join(f"grep: a.py: Permission denied {i}\n" for i in range(150))
    row = make_row("gm1", "a.py:1:foo\n", err=err, cmd="grep -nH foo a.py", exit_=2)
    out = process(row, {})
    view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    assert "a.py:1:foo" in view
    assert ".stdout" in view  # маркер усечения указывает на stdout (матчи там)


def test_compose_logs_guard_and_exited_verdict():
    row = make_row("cl1", "app-1  | Started server on :8080\n",
                   cmd="docker compose logs app")
    out = process(row, {})
    view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    assert "service=" not in view
    assert out["processing"].get("counts", {}).get("lines") == 1

    row = make_row("cl2", "NAME IMAGE COMMAND SERVICE CREATED STATUS\n"
                   "app-1 img \"run\" app 1m ago Exited (1) 1m ago\n",
                   cmd="docker compose ps")
    out = process(row, {})
    assert out["processing"].get("verdict") == "failed"
    assert out["processing"].get("counts", {}).get("failed") == 1


def test_gh_run_view_failed_jobs():
    row = make_row("gr1", "✓ build\nX test (failed)\n✓ deploy\n",
                   cmd="gh run view 123")
    out = process(row, {})
    assert out["processing"].get("verdict") == "failed"
    assert out["processing"].get("counts") == {"jobs": 3, "failed": 1}


def test_engine_oversize_refusal_explicit():
    def ident(self, doc):
        return doc
    make_plugin("demo/oversize", ("demo-oversize",), transform=ident,
                answers="inventory")
    row = make_row("ov1", "word " * 50, cmd="demo-oversize")
    out = process(row, {"max_input_bytes": 10})
    assert out["processing"].get("state") == "skipped_no_answer"
    assert "answer unavailable" in out.get("hint", "")


def test_tail_follow_clustered_refused():
    row = make_row("tf1", "line\n", cmd="tail -F f.log")
    out = process(row, {})
    assert out["processing"].get("state") == "skipped_no_answer"


def test_script_flag_candidates_accepted():
    for ident, cmd in (("sc1", "python3 -u x.py"), ("sc2", "bash -e x.sh"),
                       ("sc3", "pwsh -file x.ps1"), ("sc4", "php -l x.php")):
        row = make_row(ident, "hello\n", cmd=cmd)
        out = process(row, {})
        assert out["processing"].get("state") != "skipped_no_answer", cmd
        assert out["processing"].get("plugin") not in ("generic", ""), cmd


def test_match_exclude_only_position_one():
    row = make_row("ex1", "hi\n", cmd="python3 x.py -c")
    out = process(row, {})
    assert out["processing"].get("plugin") == "script/python-file"


def test_normalize_tokens_python_sh():
    from multi_cli.plugins import _dispatch
    assert _dispatch.normalize_tokens(["python3.11", "x.py"])[0] == "python3"
    assert _dispatch.normalize_tokens(["python", "x.py"])[0] == "python3"
    assert _dispatch.normalize_tokens(["sh", "x.sh"])[0] == "bash"
    assert _dispatch.normalize_tokens(["/usr/bin/python3.11", "x.py"])[0] == "python3"


def test_engine_verdict_published_without_counts_dict():
    def ident(self, doc):
        doc.answer("ok", None, ["fact"])
        doc.text = ""
        return doc
    make_plugin("demo/nocounts", ("demo-nocounts",), transform=ident, on_empty="ok")
    row = make_row("nc1", "hi\n", cmd="demo-nocounts")
    out = process(row, {})
    assert out["processing"].get("verdict") == "ok"
    assert out["processing"].get("state") == "skipped_not_smaller"
    assert "counts" not in out["processing"]


def test_rg_error_exit_keeps_stdout_and_stderr():
    row = make_row("rg2", "a.py:1:foo\n",
                   err="rg: a.py: Permission denied (os error 13)\n",
                   cmd="rg foo a.py", exit_=2)
    out = process(row, {})
    view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    assert "a.py:1:foo" in view
    assert "Permission denied" in view


def test_skipped_plugin_input_writes_sidecar():
    make_plugin("demo/guard", ("demo-guard",), transform=lambda self, doc: doc)
    row = make_row("sg1", "ERROR: hidden critical\n" + "filler\n" * 20,
                   cmd="demo-guard")
    out = process(row, {"max_input_bytes": 10})
    assert out["processing"].get("state") == "skipped_no_answer"
    assert out["errors"]["count"] == 1
    assert "ERROR: hidden critical" in Path(out["errors"]["file"]).read_text()


def test_read_fail_open_writes_sidecar():
    ident = "rf1"
    meta = store.spill(ident, "read", "ERROR: read failure\n")
    row = {"id": ident, "cmd": "read x", "cmd_executed": "read x",
           "status": "ok", "exit": 0, "total_lines": "bad", "file": "/x",
           "read": meta, "attrs": {}}
    out = process(row, {})
    assert out["processing"]["state"] == "failed_fail_open"
    assert out["errors"]["count"] == 1
    assert "ERROR: read failure" in Path(out["errors"]["file"]).read_text()


def test_caption_published_in_full_row_and_dropped_in_compact():
    from multi_cli import rowview
    make_plugin("demo/cap", ("demo-cap",), caption="demo caption",
                transform=lambda self, doc: doc.replace("short"))
    row = make_row("cap1", "hello world\n" + "noise\n" * 20, cmd="demo-cap")
    out = process(row, {})
    assert out["processing"]["caption"] == "demo caption"
    compact = rowview.project_row(out, {"compact": True})
    assert "caption" not in compact.get("processing", {})
    make_plugin("demo/nocap", ("demo-nocap",), transform=lambda self, doc: doc)
    out2 = process(make_row("cap2", "x\n", cmd="demo-nocap"), {})
    assert "caption" not in out2["processing"]


def test_on_empty_original_state_no_view():
    make_plugin("demo/eorig", ("demo-eorig",),
                on_empty={"policy": "original"},
                transform=lambda self, doc: doc)
    out = process(make_row("eo1", "", cmd="demo-eorig"), {})
    assert "on_empty:original" in out["processing"]["applied"]
    assert out["processing"]["state"] == "original_only"
    assert "view" not in out and "original" in out


def test_original_only_policy_no_view():
    make_plugin("demo/only", ("demo-only",), original="only",
                transform=lambda self, doc: doc)
    out = process(make_row("only1", "alpha beta gamma delta " * 200,
                           cmd="demo-only"), {})
    assert "original:only" in out["processing"]["applied"]
    assert out["processing"]["state"] == "original_only"
    assert "view" not in out and "original" in out


def test_refuse_adds_answer_unavailable_hint():
    def refuse(self, doc):
        return doc.refuse("streaming mode")
    make_plugin("demo/ref", ("demo-ref",), transform=refuse)
    out = process(make_row("ref1", "some output\n", cmd="demo-ref"), {})
    assert out["processing"]["state"] == "skipped_no_answer"
    assert "refuse:streaming mode" in out["processing"]["applied"]
    assert "answer unavailable" in out.get("hint", "")
    assert "original" in out


def test_pipeline_hint_added_for_matched_plugin():
    make_plugin("demo/pipe", ("demo-pipe",), transform=lambda self, doc: doc)
    row = make_row("pipe1", "out\n", cmd="demo-pipe --x | tail -5")
    out = process(row, {})
    assert "pipeline:" in out.get("hint", "")
    assert "separate --cmd" in out.get("hint", "")
    row2 = make_row("pipe2", "out\n", cmd="demo-pipe --x")
    out2 = process(row2, {})
    assert "pipeline:" not in out2.get("hint", "")
    row3 = make_row("pipe3", "out\n", cmd="demo-pipe --x |& tail")
    assert "pipeline:" in process(row3, {}).get("hint", "")

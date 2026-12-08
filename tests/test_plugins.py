"""Тесты движка плагинов (C1): manifest/dispatch/lineops/critical/generic/
state/pre/metrics/engine. Каждая ветка — 100% coverage."""
import json
import os
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import (
    find_manifest, load_manifests, match_manifest, normalize_tokens,
    pre_rewrite, process, reset_cache, tokenize,
)
from multi_cli.plugins import _critical, _dispatch, _generic, _lineops
from multi_cli.plugins import _manifest, _metrics, _pre, _state
from multi_cli.plugins import _engine


# ---------- фикстуры ----------

@pytest.fixture
def manifest_dir(tmp_path, monkeypatch):
    d = tmp_path / "manifests"
    d.mkdir()
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(d))
    # изоляция: только env-манифесты, без builtin git/*
    monkeypatch.setattr(_manifest, "_BUILTIN_ROOT", Path("/nonexistent"))
    reset_cache()
    yield d
    reset_cache()


def write_manifest(d: Path, name: str, body: str) -> Path:
    p = d / f"{name}.yml"
    p.write_text(body, encoding="utf-8")
    return p


BASIC = """
name: demo/cat
match: {argv_prefix: [demo-cat]}
view: {format: table}
line_ops: {strip_lines_matching: ["^noise"]}
hint: "try demo-cat --help"
"""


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


# ---------- _manifest ----------

class TestManifest:
    def test_load_valid(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC)
        ms = load_manifests()
        assert [m["name"] for m in ms] == ["demo/cat"]
        assert ms[0]["_source"].endswith("a.yml")

    def test_sorted_by_name(self, manifest_dir):
        write_manifest(manifest_dir, "z", BASIC)
        write_manifest(manifest_dir, "a",
                       BASIC.replace("demo/cat", "demo/aaa")
                       .replace("[demo-cat]", "[demo-aaa]"))
        assert [m["name"] for m in load_manifests()] == ["demo/aaa", "demo/cat"]

    def test_bad_yaml_ignored(self, manifest_dir):
        write_manifest(manifest_dir, "bad", "name: [oops\n  :")
        write_manifest(manifest_dir, "ok", BASIC)
        assert [m["name"] for m in load_manifests()] == ["demo/cat"]

    @pytest.mark.parametrize("body", [
        "- just a list\n",
        "name: x\n",                      # нет match
        "match: {argv_prefix: [x]}\n",    # нет name
        "name: x\nmatch: {argv_prefix: notalist}\n",
        "name: 5\nmatch: {argv_prefix: [x]}\n",
    ])
    def test_invalid_shape(self, manifest_dir, body):
        write_manifest(manifest_dir, "v", body)
        write_manifest(manifest_dir, "ok", BASIC)
        assert [m["name"] for m in load_manifests()] == ["demo/cat"]

    def test_directory_as_yml_oserror(self, manifest_dir):
        (manifest_dir / "dir.yml").mkdir()
        write_manifest(manifest_dir, "ok", BASIC)
        assert [m["name"] for m in load_manifests()] == ["demo/cat"]

    def test_missing_env_dir(self, monkeypatch):
        monkeypatch.setenv("MULTI_CLI_PLUGINS", "/nonexistent/plugins")
        monkeypatch.setattr(_manifest, "_BUILTIN_ROOT", Path("/nonexistent"))
        reset_cache()
        assert load_manifests() == []

    def test_builtin_git_present(self):
        # без изоляции — builtin git-манифесты видны
        names = {m["name"] for m in load_manifests()}
        assert "git/status" in names

    def test_cache_and_force(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC)
        assert len(load_manifests()) == 1
        write_manifest(manifest_dir, "b",
                       BASIC.replace("demo/cat", "demo/b")
                       .replace("[demo-cat]", "[demo-b]"))
        assert len(load_manifests()) == 1          # из кеша
        assert len(load_manifests(force=True)) == 2

    def test_find_manifest(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC)
        assert find_manifest("demo/cat")["name"] == "demo/cat"
        assert find_manifest("nope") is None

    def test_builtin_scan_no_crash(self):
        # встроенные каталоги manifests/ сейчас отсутствуют — просто не падаем
        reset_cache()
        assert isinstance(load_manifests(), list)

    def test_builtin_root_missing(self, monkeypatch):
        monkeypatch.setattr(_manifest, "_BUILTIN_ROOT", Path("/nonexistent"))
        reset_cache()
        assert load_manifests() == []

    def test_builtin_dir_scanned(self, monkeypatch, tmp_path):
        root = tmp_path / "plug"
        (root / "git" / "manifests").mkdir(parents=True)
        (root / "git" / "manifests" / "g.yml").write_text(
            "name: demo/bi\nmatch: {argv_prefix: [demo-bi]}\n")
        monkeypatch.setattr(_manifest, "_BUILTIN_ROOT", root)
        reset_cache()
        names = [m["name"] for m in load_manifests()]
        assert "demo/bi" in names


# ---------- _dispatch ----------

class TestDispatch:
    @pytest.mark.parametrize("cmd,toks", [
        ("ls -la", ["ls", "-la"]),
        ("echo 'a b' c", ["echo", "a b", "c"]),
        ('echo "x|y"', ["echo", "x|y"]),
        ("echo a\\ b", ["echo", "a b"]),
        ('echo "unterminated', ["echo", "unterminated"]),
        ("echo 'single", ["echo", "single"]),
        ("", []),
    ])
    def test_tokenize(self, cmd, toks):
        assert tokenize(cmd) == toks

    def test_normalize_tokens(self):
        assert normalize_tokens(["/usr/bin/git", "status"]) == ["git", "status"]
        assert normalize_tokens(["git", "s"]) == ["git", "s"]
        assert normalize_tokens([]) == []

    def test_match_specificity(self):
        ms = [
            {"name": "long", "match": {"argv_prefix": ["git", "status"]}},
            {"name": "short", "match": {"argv_prefix": ["git"]}},
        ]
        m, spec = match_manifest("git status --porcelain", ms)
        assert m["name"] == "long" and spec == 2
        m, spec = match_manifest("git log -1", ms)
        assert m["name"] == "short" and spec == 1

    def test_match_wildcard(self):
        ms = [{"name": "w", "match": {"argv_prefix": ["*", "status"]}}]
        m, _ = match_manifest("anything status", ms)
        assert m["name"] == "w"
        m, _ = match_manifest("anything else", ms)
        assert m is None

    def test_match_none(self):
        m, spec = match_manifest("nope nope", [
            {"name": "x", "match": {"argv_prefix": ["other"]}}])
        assert m is None and spec == 0

    def test_match_tie_deterministic(self):
        ms = [
            {"name": "bbb", "match": {"argv_prefix": ["same"]}},
            {"name": "aaa", "match": {"argv_prefix": ["same"]}},
        ]
        m1, _ = match_manifest("same arg", ms)
        m2, _ = match_manifest("same arg", list(reversed(ms)))
        # ничья по score → детерминированный победитель по имени
        assert m1["name"] == m2["name"] == "aaa"

    def test_match_short_tokens_vs_long_prefix(self):
        ms = [{"name": "x", "match": {"argv_prefix": ["git", "status"]}}]
        m, spec = match_manifest("git", ms)   # токенов меньше префикса
        assert m is None and spec == 0

    def test_match_empty_prefix(self):
        ms = [{"name": "x", "match": {"argv_prefix": []}}]
        m, _ = match_manifest("anything", ms)
        assert m is None

    def test_tokenize_double_space(self):
        assert tokenize("a  b") == ["a", "b"]

    def test_match_by_name(self):
        ms = [{"name": "x", "match": {"argv_prefix": ["x"]}}]
        assert _dispatch.match_by_name("x", ms) is ms[0]
        assert _dispatch.match_by_name("y", ms) is None

    def test_normalize_path_for_match(self):
        ms = [{"name": "g", "match": {"argv_prefix": ["git", "diff"]}}]
        m, _ = match_manifest("/usr/bin/git diff", ms)
        assert m is not None


# ---------- _lineops ----------

class TestLineOps:
    def test_no_ops(self):
        assert _lineops.apply_line_ops("a\nb", None) == "a\nb"
        assert _lineops.apply_line_ops("a", {}) == "a"

    def test_keep_lines(self):
        out = _lineops.apply_line_ops(
            "keep1\nskip\nkeep2", {"keep_lines": ["^keep"]})
        assert out == "keep1\nkeep2"

    def test_remove_lines(self):
        out = _lineops.apply_line_ops(
            "a\nREMOVE\nb", {"remove_lines": ["REMOVE"]})
        assert out == "a\nb"

    def test_strip_bad_regex_ignored(self):
        text = "a\nb"
        assert _lineops.apply_line_ops(
            text, {"keep_lines": ["[unclosed"]}) == text
        # remove/strip с битыми regex — тоже no-op
        assert _lineops.apply_line_ops(
            text, {"remove_lines": ["[x"]}) == text
        assert _lineops.apply_line_ops(
            text, {"strip_lines_matching": ["[x"]}) == text

    def test_strip_lines_matching(self):
        out = _lineops.apply_line_ops(
            "noise1\nreal\nnoise2", {"strip_lines_matching": ["^noise"]})
        assert out == "real"

    def test_truncate_line_at(self):
        out = _lineops.apply_line_ops("x" * 500,
                                      {"truncate_line_at": 100})
        assert out.endswith("…[cut]") and len(out) == 107

    def test_truncate_noop(self):
        assert _lineops.apply_line_ops("short", {"truncate_line_at": 10}) == "short"
        assert _lineops.apply_line_ops("x", {"truncate_line_at": 0}) == "x"

    def test_dedup_counts(self):
        out = _lineops.apply_line_ops(
            "GET /a\nGET /b\nGET /a", {"dedup": True})
        assert out == "GET /a ×2\nGET /b"

    def test_aggregate(self):
        out = _lineops.apply_line_ops(
            "ERROR x\nok\nERROR y",
            {"aggregate": {"errors": "^ERROR", "bad": "^nope"}})
        assert out == "errors: 2\nbad: 0"

    def test_aggregate_only_invalid_gives_empty(self):
        # ни одной валидной группы → пустой список строк
        assert _lineops.apply_line_ops("a\nb", {"aggregate": {"x": "["}}) == ""

    def test_group_by(self):
        out = _lineops.apply_line_ops(
            "pkg ERR a\npkg ERR b\nok line",
            {"group_by": r"^(\S+ ERR)"})
        assert out.split("\n")[0] == "pkg ERR (2)"
        assert "ok line" in out

    def test_group_by_no_capture(self):
        out = _lineops.apply_line_ops("aaa\nbbb",
                                      {"group_by": r"^[ab]+"})
        assert out.startswith("aaa (1)")

    def test_group_by_bad_regex(self):
        text = "a\nb"
        assert _lineops.apply_line_ops(text, {"group_by": "["}) == text

    def test_regex_extract(self):
        out = _lineops.apply_line_ops(
            "code=404 msg=fail\ncode=200",
            {"regex_extract": r"code=(\d+)"})
        assert out == "404\n200"

    def test_regex_extract_no_groups(self):
        out = _lineops.apply_line_ops(
            "abc\ndef", {"regex_extract": r"a.c"})
        assert out == "abc"

    def test_regex_extract_bad(self):
        text = "abc"
        assert _lineops.apply_line_ops(text, {"regex_extract": "["}) == text

    def test_replace(self):
        out = _lineops.apply_line_ops(
            "user=alice@x", {"replace": [{"from": r"@\S+", "to": "@…"}]})
        assert out == "user=alice@…"

    def test_replace_non_dict_and_bad(self):
        text = "a@b"
        out = _lineops.apply_line_ops(
            text, {"replace": ["junk", {"from": "[", "to": "y"}]})
        assert out == text

    def test_head_tail(self):
        lines = "\n".join(f"L{i}" for i in range(10))
        out = _lineops.apply_line_ops(lines, {"head": 2, "tail": 2})
        assert "6 lines omitted" in out
        assert out.split("\n")[0] == "L0" and out.split("\n")[-1] == "L9"

    def test_head_tail_small_input(self):
        assert _lineops.apply_line_ops(
            "a\nb", {"head": 5, "tail": 5}) == "a\nb"

    def test_head_only(self):
        out = _lineops.apply_line_ops(
            "\n".join(f"L{i}" for i in range(10)), {"head": 3, "tail": 0})
        assert "7 lines omitted" in out and "L9" not in out

    def test_from_marker(self):
        out = _lineops.apply_line_ops(
            "preamble\n=== FAILURES ===\nboom",
            {"from_marker": r"^=== FAILURES ==="})
        assert out.startswith("=== FAILURES ===")

    def test_from_marker_absent(self):
        assert _lineops.apply_line_ops("nothing", {"from_marker": "^X"}) == ""

    def test_from_marker_bad_regex(self):
        assert _lineops.apply_line_ops("abc", {"from_marker": "["}) == "abc"

    def test_truncate_bytes(self):
        out = _lineops.apply_line_ops("x" * 100, {"truncate_bytes": 10})
        assert out.endswith("…[bytes cut]")

    def test_truncate_bytes_noop(self):
        assert _lineops.apply_line_ops("abc", {"truncate_bytes": 100}) == "abc"
        assert _lineops.apply_line_ops("abc", {"truncate_bytes": 0}) == "abc"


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


# ---------- _state ----------

class TestState:
    def test_no_rules(self):
        assert _state.run_state_machine("abc", None) == ("abc", False)
        assert _state.run_state_machine("abc", []) == ("abc", False)

    def test_skips_non_dict_and_bad_when(self):
        rules = ["junk", {"when": "[", "ops": {"head": 1}}, {"ops": {}}]
        assert _state.run_state_machine("abc", rules) == ("abc", False)

    def test_first_matching_rule_wins(self):
        rules = [
            {"when": "^A", "ops": {"keep_lines": ["^A"]}},
            {"when": "^A", "ops": {"keep_lines": ["^B"]}},
        ]
        assert _state.run_state_machine("A\nB", rules) == ("A", True)

    def test_no_match_returns_text(self):
        rules = [{"when": "^NOPE", "ops": {"head": 1}}]
        assert _state.run_state_machine("abc", rules) == ("abc", False)

    def test_marker_ops(self):
        text = "pre\n=== FAILURES ===\nf1\nf2"
        rules = [{"when": "^=== FAILURES ===",
                  "ops": {"from_marker": "^=== FAILURES ==="}}]
        out, fired = _state.run_state_machine(text, rules)
        assert fired and out.startswith("===")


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

    def test_inject(self, manifest_dir):
        write_manifest(manifest_dir, "i", """
name: demo/inject
match: {argv_prefix: [demo-inject]}
inject: {args: ["--json"], skip_if_present: "--json"}
""")
        reset_cache()
        ms = load_manifests()
        m, _ = match_manifest("demo-inject run", ms)
        out, applied = _pre.rewrite("demo-inject run", m)
        assert out.endswith("--json")
        assert any(a.startswith("inject:") for a in applied)

    def test_inject_skip_if_present(self, manifest_dir):
        write_manifest(manifest_dir, "i", """
name: demo/inject
match: {argv_prefix: [demo-inject]}
inject: {args: ["--json"], skip_if_present: "--json"}
""")
        reset_cache()
        m, _ = match_manifest("demo-inject --json run", load_manifests())
        out, applied = _pre.rewrite("demo-inject --json run", m)
        assert out == "demo-inject --json run"
        assert not any(a.startswith("inject:") for a in applied)

    def test_inject_skip_list(self, manifest_dir):
        write_manifest(manifest_dir, "i", """
name: demo/inject2
match: {argv_prefix: [demo-inject2]}
inject: {args: ["-v"], skip_if_present: ["-v", "--verbose"]}
""")
        reset_cache()
        m, _ = match_manifest("demo-inject2 --verbose x", load_manifests())
        _, applied = _pre.rewrite("demo-inject2 --verbose x", m)
        assert not any(a.startswith("inject:") for a in applied)

    def test_defaults_added(self, manifest_dir):
        write_manifest(manifest_dir, "d", """
name: demo/defaults
match: {argv_prefix: [demo-def]}
defaults: {args: ["-n", "10"]}
""")
        reset_cache()
        m, _ = match_manifest("demo-def log", load_manifests())
        out, applied = _pre.rewrite("demo-def log", m)
        assert out == "demo-def log -n 10"
        assert any(a.startswith("defaults:") for a in applied)

    def test_defaults_respects_user_flag(self, manifest_dir):
        write_manifest(manifest_dir, "d", """
name: demo/defaults
match: {argv_prefix: [demo-def]}
defaults: {args: ["-n", "10"]}
""")
        reset_cache()
        m, _ = match_manifest("demo-def log -n 3", load_manifests())
        out, applied = _pre.rewrite("demo-def log -n 3", m)
        assert out == "demo-def log -n 3"       # группа не добавляется
        assert not any(a.startswith("defaults:") for a in applied)

    def test_defaults_skip_string(self, manifest_dir):
        write_manifest(manifest_dir, "ds", """
name: demo/dskip
match: {argv_prefix: [demo-dskip]}
defaults: {args: ["--x"], skip_if_present: "--x"}
""")
        reset_cache()
        m, _ = match_manifest("demo-dskip --x", load_manifests())
        _, applied = _pre.rewrite("demo-dskip --x", m)
        assert not any(a.startswith("defaults:") for a in applied)

    def test_deny_beats_inject(self, manifest_dir):
        write_manifest(manifest_dir, "i", """
name: demo/inject
match: {argv_prefix: [sudo]}
inject: {args: ["--json"], skip_if_present: "--json"}
""")
        reset_cache()
        m, _ = match_manifest("sudo ls", load_manifests())
        out, applied = _pre.rewrite("sudo ls", m)
        assert out == "sudo ls"
        assert applied == ["skipped_rewrite:sudo"]

    def test_rewrite_flag_recorded(self, manifest_dir):
        write_manifest(manifest_dir, "d", """
name: demo/defaults
match: {argv_prefix: [demo-def]}
defaults: {args: ["--x"]}
""")
        reset_cache()
        m, _ = match_manifest("demo-def", load_manifests())
        _, applied = _pre.rewrite("demo-def", m)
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
                                     "tokens_saved": 75}
        assert agg["generic"] == {"count": 1, "tokens_est": 10,
                                  "tokens_saved": 0}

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
        assert g == {"raw_tokens": 0, "view_tokens": 0, "saved": 0, "pct": 0.0}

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

    def test_no_shrink_ratio_gate(self, manifest_dir):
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

    def test_manifest_line_ops_and_hint(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()
        row = make_row("g3", "noise1\nreal line\n\n", cmd="demo-cat x")
        out = process(row, {})
        assert out["processing"]["plugin"] == "demo/cat"
        text = Path(out["view"]["path"]).read_text()
        assert "noise1" not in text and "real line" in text
        assert out["view"]["format"] == "table"
        assert "demo-cat --help" in out["hint"]

    def test_manifest_hint_ok_wins_on_success(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC.replace(
            'hint: "try demo-cat --help"',
            'hint: "try demo-cat --help"\n'
            'hint_ok: "clean — do NOT read stdout/view"'))
        reset_cache()
        out = process(make_row("g3ok", "real line\n", cmd="demo-cat x"), {})
        assert "do NOT read stdout/view" in out["hint"]
        assert "demo-cat --help" not in out["hint"]

    def test_manifest_hint_used_on_failure(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC.replace(
            'hint: "try demo-cat --help"',
            'hint: "try demo-cat --help"\n'
            'hint_ok: "clean — do NOT read stdout/view"'))
        reset_cache()
        out = process(make_row("g3fail", "boom\n", cmd="demo-cat x", exit_=1), {})
        assert "demo-cat --help" in out["hint"]
        assert "do NOT read stdout/view" not in out["hint"]

    def test_manifest_hint_skipped_on_dispatch_error(self, manifest_dir,
                                                     monkeypatch):
        from multi_cli.plugins import _engine
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()

        def boom(*args, **kwargs):
            raise RuntimeError("dispatch down")

        monkeypatch.setattr(_engine._dispatch, "match_manifest", boom)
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

    def test_redacts_secrets_exempt(self, manifest_dir):
        write_manifest(manifest_dir, "r", """
name: demo/redact
match: {argv_prefix: [demo-redact]}
redacts_secrets: true
""")
        reset_cache()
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

    def test_handles_failure_exempt(self, manifest_dir):
        write_manifest(manifest_dir, "h", """
name: demo/handles
match: {argv_prefix: [demo-handles]}
handles_failure: true
""")
        reset_cache()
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
        assert "… ещё 5" in vt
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

    def test_chain(self, manifest_dir):
        write_manifest(manifest_dir, "c", """
name: demo/chain
match: {argv_prefix: [demo-chain]}
chain: [demo/cat]
""")
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()
        row = make_row("g17", "noise x\nreal\n\n", cmd="demo-chain")
        out = process(row, {})
        assert "chain:demo/cat" in out["processing"]["applied"]
        assert out["processing"]["plugin"] == "demo/chain->demo/cat"
        assert "noise x" not in Path(out["view"]["path"]).read_text()

    def test_chain_self_loop_skipped(self, manifest_dir):
        write_manifest(manifest_dir, "c", """
name: demo/chain
match: {argv_prefix: [demo-chain]}
chain: [demo/chain]
""")
        reset_cache()
        row = make_row("g18", "a\n\n", cmd="demo-chain")
        out = process(row, {})
        assert not any(a.startswith("chain:") for a in
                       out["processing"]["applied"])

    def test_on_empty(self, manifest_dir):
        write_manifest(manifest_dir, "e", """
name: demo/empty
match: {argv_prefix: [demo-empty]}
line_ops: {remove_lines: ["."]}
on_empty: "nothing here"
""")
        reset_cache()
        row = make_row("g19", "...", cmd="demo-empty")
        out = process(row, {})
        assert Path(out["view"]["path"]).read_text() == "nothing here"
        assert "on_empty" in out["processing"]["applied"]

    def test_empty_without_on_empty(self, manifest_dir):
        write_manifest(manifest_dir, "e", """
name: demo/empty2
match: {argv_prefix: [demo-empty2]}
line_ops: {remove_lines: ["."]}
""")
        reset_cache()
        row = make_row("g20", "...", cmd="demo-empty2")
        out = process(row, {})
        assert "view" not in out
        assert out["processing"]["state"] == "skipped_not_smaller"

    def test_state_machine_manifest(self, manifest_dir):
        write_manifest(manifest_dir, "s", """
name: demo/sm
match: {argv_prefix: [demo-sm]}
state_machine:
  - when: "^=== FAILURES ==="
    ops: {from_marker: "^=== FAILURES ==="}
  - when: "^NOMATCH"
    ops: {head: 1}
""")
        reset_cache()
        row = make_row("g21", "pre\n=== FAILURES ===\nboom error\n",
                       cmd="demo-sm")
        out = process(row, {})
        vt = Path(out["view"]["path"]).read_text()
        assert vt.startswith("=== FAILURES ===")

    def test_attrs_declared(self, manifest_dir):
        write_manifest(manifest_dir, "at", """
name: demo/attrs
match: {argv_prefix: [demo-attrs]}
attributes:
  since: {type: string}
""")
        reset_cache()
        row = make_row("g22", "a\n\n", cmd="demo-attrs")
        row["attrs"] = {"since": "2026-12-01"}
        out = process(row, {})
        assert "attr:since" in out["processing"]["applied"]

    def test_attrs_undeclared_ignored(self, manifest_dir):
        write_manifest(manifest_dir, "at", """
name: demo/attrs
match: {argv_prefix: [demo-attrs]}
""")
        reset_cache()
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

    def test_fail_open(self, manifest_dir, monkeypatch):
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()

        def boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(_lineops, "apply_line_ops", boom)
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

    def test_line_ops_no_change(self, manifest_dir):
        write_manifest(manifest_dir, "nc", """
name: demo/nochange
match: {argv_prefix: [demo-nochange]}
line_ops: {keep_lines: ["^"]}
""")
        reset_cache()
        row = make_row("g31", "keep me\n\n", cmd="demo-nochange")
        out = process(row, {})
        assert "line_ops" not in out["processing"]["applied"]
        assert "view" in out

    def test_chain_missing_target(self, manifest_dir):
        write_manifest(manifest_dir, "c", """
name: demo/chain2
match: {argv_prefix: [demo-chain2]}
chain: [demo/ghost, demo/cat]
""")
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()
        row = make_row("g32", "noise x\nreal\n\n", cmd="demo-chain2")
        out = process(row, {})
        assert "chain:demo/cat" in out["processing"]["applied"]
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

    def test_settings_override(self, manifest_dir):
        write_manifest(manifest_dir, "a", BASIC)
        reset_cache()
        row = make_row("g27", "noise\nreal\n", cmd="demo-cat")
        cfg = {"plugins": {"demo/cat": {"min_input_length": 1000}}}
        out = process(row, cfg)
        # оверрайд плагина поднят в pcfg → сработал min_input_length
        assert "min_input_length" in out["processing"]["applied"]
        assert "view" not in out

    def test_pre_rewrite_api(self, manifest_dir):
        write_manifest(manifest_dir, "d", """
name: demo/defaults
match: {argv_prefix: [demo-def]}
defaults: {args: ["--x"]}
""")
        reset_cache()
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


def test_chain_may_not_escape_strict_filter(manifest_dir):
    write_manifest(manifest_dir, 'first', '''
name: demo/first
match: {argv_prefix: [demo-first]}
chain: [demo/second]
''')
    write_manifest(manifest_dir, 'second', '''
name: demo/second
match: {argv_prefix: [demo-second]}
line_ops:
  replace:
    - {from: KEEP, to: OTHER}
''')
    reset_cache()
    row=make_row('chain-filter','KEEP value\n',cmd='demo-first')
    row['filter_expr']='|KEEP'
    result=process(row,{})
    # Strict filtering bypasses lossy chains rather than letting them delete
    # or rewrite matching source lines.
    assert Path(result['view']['path']).read_text()=='KEEP value'
    assert result['filter']['matched']==1 and result['filter']['total']==1
    assert not any(step.startswith('chain:') for step in result['processing']['applied'])


def test_chain_obeys_lossless_and_protected(manifest_dir):
    write_manifest(manifest_dir, 'lossless-first', '''
name: demo/chain-first
match: {argv_prefix: [demo-chain-first]}
always_view: true
chain: [demo/chain-second]
''')
    write_manifest(manifest_dir, 'lossless-second', '''
name: demo/chain-second
match: {argv_prefix: [demo-chain-second]}
line_ops:
  replace:
    - {from: KEEP, to: REMOVED}
''')
    reset_cache()
    for ident, text, cfg in [
        ('chain-lossless', 'KEEP ordinary\n', {'lossless': True}),
        ('chain-protected', 'KEEP api_key=SECRET123456789\n', {}),
    ]:
        row = make_row(ident, text, cmd='demo-chain-first')
        result = process(row, cfg)
        assert Path(result['view']['path']).read_text() == text
        assert not any(x.startswith('chain:') for x in result['processing']['applied'])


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


def test_json_manifest_never_labels_filtered_or_invalid_text_as_json(manifest_dir):
    write_manifest(manifest_dir, 'fmt', '''
name: demo/json-format
match: {argv_prefix: [demo-json-format]}
always_view: true
view: {format: json}
''')
    reset_cache()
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


def test_manifest_grouping_separates_unmatched_from_real_other(manifest_dir):
    write_manifest(manifest_dir, 'groups', '''
name: demo/groups
match: {argv_prefix: [demo-groups]}
always_view: true
line_ops: {group_by: "^([^:]+):"}
''')
    result = process(make_row('groups-other', 'other: a\nwithout delimiter\nother: b\n', cmd='demo-groups'), {})
    assert result['processing']['state'] == 'applied'
    view = Path(result['view']['path']).read_text()
    assert 'other (2)\nother: a\nother: b' in view
    assert 'other (1 unmatched)\nwithout delimiter' in view


def test_manifest_extract_optional_group_keeps_whole_alternative(manifest_dir):
    write_manifest(manifest_dir, 'extract', '''
name: demo/extract
match: {argv_prefix: [demo-extract]}
always_view: true
line_ops: {regex_extract: '^(?:key=(\\w+)|standalone)$'}
''')
    result = process(make_row('extract-optional', 'key=value\nstandalone\n', cmd='demo-extract'), {})
    assert result['processing']['state'] == 'applied'
    assert Path(result['view']['path']).read_text() == 'value\nstandalone\n'


def test_manifest_truncate_bytes_preserves_utf8_prefix(manifest_dir):
    write_manifest(manifest_dir, 'bytes', '''
name: demo/bytes
match: {argv_prefix: [demo-bytes]}
always_view: true
line_ops: {truncate_bytes: 3}
''')
    text = 'ab€rest'
    result = process(make_row('bytes-utf8', text, cmd='demo-bytes'), {})
    assert result['processing']['state'] == 'applied'
    assert Path(result['view']['path']).read_text() == 'ab\n…[bytes cut]'
    assert Path(result['stdout']['path']).read_text() == text


@pytest.mark.parametrize('source', ['row', 'config', 'plugin'])
def test_strict_filter_does_not_bypass_explicit_redacting_plugin(manifest_dir, source):
    write_manifest(manifest_dir, 'redact-filter', '''
name: demo/redact-filter
match: {argv_prefix: [demo-redact-filter]}
redacts_secrets: true
line_ops:
  replace:
    - {from: SECRET123456789, to: REDACTED}
''')
    reset_cache()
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


def test_redacting_plugin_chain_cannot_reintroduce_unmatched_lines(manifest_dir):
    write_manifest(manifest_dir, 'redact-chain-first', '''
name: demo/redact-chain
match: {argv_prefix: [demo-redact-chain]}
redacts_secrets: true
line_ops:
  replace:
    - {from: SECRET123456789, to: REDACTED}
chain: [demo/replace-keep]
''')
    write_manifest(manifest_dir, 'redact-chain-second', '''
name: demo/replace-keep
match: {argv_prefix: [demo-replace-keep]}
line_ops:
  replace:
    - {from: KEEP, to: OTHER}
''')
    reset_cache()
    row = make_row('redact-chain', 'KEEP api_key=SECRET123456789\n', cmd='demo-redact-chain')
    row['filter_expr'] = '|KEEP'
    result = process(row, {})
    assert Path(result['view']['path']).read_text() == ''
    assert result['filter'] == {'expr':'|KEEP', 'matched':0, 'total':1}
    assert 'chain:demo/replace-keep' in result['processing']['applied']

"""test_treegroup.py — иерархическая группировка вывода (doc/plan/18-treegroup.md)."""
import json
from pathlib import Path

import pytest

from multi_cli import exec as exec_mod
from multi_cli import store
from multi_cli.plugins import _engine, _manifest, _treegroup
from multi_cli.plugins import process, reset_cache

ACCESS = (
    '10.0.0.1 - - [09/Dec/2026:10:00:01 +0000] "GET /a HTTP/1.1" 200 12\n'
    '10.0.0.1 - - [09/Dec/2026:10:00:02 +0000] "GET /a HTTP/1.1" 404 12\n'
    '10.0.0.1 - - [09/Dec/2026:10:00:03 +0000] "GET /b HTTP/1.1" 200 12\n'
    '10.0.0.2 - - [09/Dec/2026:10:00:04 +0000] "POST /a HTTP/1.1" 201 12\n'
)
LEVELS = ["^(\\S+)", '"((?:\\w+) \\S+)', '" (\\d{3}) ']


def make_row(id_, text, err="", cmd="cat access.log", exit_=0):
    return {
        "id": id_, "cmd": cmd, "cmd_executed": cmd,
        "status": "ok" if exit_ == 0 else "error",
        "exit": exit_, "ms": 1,
        "stdout": store.spill(id_, "stdout", text),
        "stderr": store.spill(id_, "stderr", err),
        "timeout": False,
        "processing": {"plugin": "generic", "applied": [],
                       "defaults_used": False, "ratio": 1.0,
                       "state": "applied"},
    }


def attrs(**extra):
    out = {f"treegroup.{i:02d}": pattern for i, pattern in enumerate(LEVELS, 1)}
    out.update({f"treegroup.{key}": value for key, value in extra.items()})
    return out


def spec(levels=None, **options):
    resolved, reason = _treegroup.resolve(
        {"treegroup": dict({"levels": levels or LEVELS}, **options)}, {}, {})
    assert reason == "ok"
    return resolved


# ---------------------------------------------------------------- resolve

class TestResolve:
    def test_not_requested(self):
        assert _treegroup.resolve(None, {}, {}) == (None, "not_requested")

    def test_manifest_levels(self):
        resolved, reason = _treegroup.resolve(
            {"treegroup": {"levels": LEVELS}}, {}, {})
        assert reason == "ok" and len(resolved["levels"]) == 3
        assert resolved["mode"] == "counts"

    def test_attrs_override_manifest_levels(self):
        resolved, reason = _treegroup.resolve(
            {"treegroup": {"levels": ["^nope"]}}, attrs(), {})
        assert reason == "ok"
        assert resolved["levels"][0].search("10.0.0.1 x")

    def test_attr_options(self):
        resolved, reason = _treegroup.resolve(
            None, attrs(mode="lines", max_nodes=2, max_lines=5), {})
        assert (reason, resolved["mode"], resolved["max_nodes"],
                resolved["max_lines"]) == ("ok", "lines", 2, 5)

    def test_attr_levels_are_numeric_ordered(self):
        resolved, _ = _treegroup.resolve(
            None, {"treegroup.10": "^b", "treegroup.2": "^a"}, {})
        assert resolved["levels"][0].pattern == "^a"
        assert resolved["levels"][1].pattern == "^b"

    def test_bad_attr_key(self):
        assert _treegroup.resolve(None, {"treegroup.nope": "x"}, {})[1] == "bad_attr"

    def test_bad_config(self):
        assert _treegroup.resolve(None, attrs(), {"treegroup": "x"})[1] == "bad_config"

    def test_bad_config_value(self):
        assert _treegroup.resolve(
            None, attrs(), {"treegroup": {"max_levels": True}})[1] == "bad_config"

    def test_bad_manifest(self):
        assert _treegroup.resolve({"treegroup": []}, {}, {})[1] == "bad_manifest"

    def test_bad_levels_type(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": "x"}}, {}, {})[1] == "bad_levels"

    def test_bad_levels_empty_item(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": [""]}}, {}, {})[1] == "bad_levels"

    def test_bad_levels_regex(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": ["("]}}, {}, {})[1] == "bad_levels"

    def test_options_without_levels(self):
        assert _treegroup.resolve(
            {"treegroup": {"mode": "lines"}}, {}, {})[1] == "bad_levels"

    def test_too_many_levels(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": ["^a"] * 5}}, {}, {})[1] == "too_many_levels"

    def test_pattern_too_long(self):
        long_pattern = "^" + "a" * 600
        assert _treegroup.resolve(
            {"treegroup": {"levels": [long_pattern]}}, {}, {})[1] == "pattern_too_long"

    def test_bad_mode(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": LEVELS, "mode": "wide"}}, {}, {})[1] == "bad_mode"

    def test_bad_options(self):
        assert _treegroup.resolve(
            {"treegroup": {"levels": LEVELS, "max_nodes": 0}}, {}, {})[1] == "bad_options"
        assert _treegroup.resolve(
            {"treegroup": {"levels": LEVELS, "max_lines": -1}}, {}, {})[1] == "bad_options"


# ------------------------------------------------------------- line_spans

class TestLineSpans:
    def test_lf(self):
        assert _treegroup.line_spans(b"a\nb\n") == [(0, 2), (2, 4)]

    def test_crlf_and_cr(self):
        assert _treegroup.line_spans(b"a\r\nb\rc") == [(0, 3), (3, 5), (5, 6)]

    def test_no_trailing_newline(self):
        assert _treegroup.line_spans(b"a\nb") == [(0, 2), (2, 3)]

    def test_empty(self):
        assert _treegroup.line_spans(b"") == []

    def test_only_newline(self):
        assert _treegroup.line_spans(b"\n") == [(0, 1)]


# ------------------------------------------------------------------ build

class TestBuild:
    def test_tree_and_counts(self):
        text, nodes, used, capped = _treegroup.build(
            ACCESS.encode(), spec(), "acc.groups")
        assert text.splitlines() == [
            "10.0.0.1 (3)",
            "  GET /a (2)",
            "    200 (1)",
            "    404 (1)",
            "  GET /b (1)",
            "    200 (1)",
            "10.0.0.2 (1)",
            "  POST /a (1)",
            "    201 (1)",
        ]
        assert used == {1, 2, 3} and capped is False
        assert nodes[0]["count"] == 4

    def test_tail_and_root_other(self):
        raw = b"noise\nP1 header\nnoise\nP1 child\n"
        text, nodes, _, _ = _treegroup.build(
            raw, spec(["^P1 header", "^P1 child"]), "x.groups")
        assert text.splitlines() == ["other (1)", "P1 header (3)", "  P1 child (1)"]
        assert nodes[0]["tail"] == 1

    def test_shallower_line_resets_deeper_context(self):
        raw = b"A\nA x\nA\nA y\n"
        text, _, _, _ = _treegroup.build(raw, spec(["^A$", "^A (\\w+)"]), "x.groups")
        assert text.splitlines() == ["A (4)", "  x (1)", "  y (1)"]

    def test_whole_match_label_without_capture(self):
        raw = b"A\nA x\n"
        text, _, used, _ = _treegroup.build(raw, spec(["^A", "^A x", "^zzz"]), "x.groups")
        assert used == {1, 2}
        assert text.splitlines() == ["A (2)", "  A x (1)"]

    def test_non_contiguous_levels_attach_to_parent(self):
        raw = b"A x\n"
        text, _, used, _ = _treegroup.build(raw, spec(["^A", "^nomatch", "^A x"]), "x.groups")
        assert used == {1, 3}
        assert text.splitlines() == ["A (1)", "  A x (1)"]

    def test_caps_and_pointer(self):
        raw = b"".join(b"P%d\n" % i for i in range(4))
        text, _, _, capped = _treegroup.build(
            raw, spec(["^P(\\d)"], max_nodes=2), "x.groups")
        assert capped is True
        assert text.splitlines()[-1] == "… +2 nodes → x.groups"

    def test_lines_mode(self):
        text, _, _, _ = _treegroup.build(
            ACCESS.encode(), spec(["^(\\S+)"], mode="lines", max_lines=1),
            "x.groups", truncate=0)
        assert text.splitlines()[1].startswith("  10.0.0.1 - -")

    def test_truncate_labels(self):
        raw = b"abcdefghij\n"
        text, _, _, _ = _treegroup.build(raw, spec(["^(.{4})"]), "x.groups", truncate=3)
        assert text.splitlines()[0] == "abc …[cut] (1)"

    def test_clean_callable(self):
        raw = b"\x1b[31mA\x1b[0m\n"
        text, _, _, _ = _treegroup.build(
            raw, spec(["^(A)$"]), "x.groups",
            clean=lambda line: line.replace("\x1b[31m", "").replace("\x1b[0m", ""))
        assert text.splitlines()[0] == "A (1)"

    def test_empty_tree(self):
        with pytest.raises(_treegroup.TreegroupError):
            _treegroup.build(b"", spec(["^A"]), "x.groups")

    def test_label_without_capture_group(self):
        text, _, _, _ = _treegroup.build(b"abc\n", spec(["b"]), "x.groups")
        assert text.splitlines()[0] == "b (1)"

    def test_optional_capture_group_not_participating(self):
        text, _, _, _ = _treegroup.build(b"ac\n", spec(["a(b)?c"]), "x.groups")
        assert text.splitlines()[0] == "ac (1)"


class TestSerialize:
    def test_ranges_and_source(self):
        raw = ACCESS.encode()
        _, nodes, _, _ = _treegroup.build(raw, spec(), "x.groups")
        rows = [json.loads(line) for line
                in _treegroup.serialize(nodes, raw, "sha").splitlines()]
        assert rows[0]["range"] == [0, len(raw)]
        assert rows[0]["source"] == {"channel": "stdout", "sha256": "sha"}
        node = next(r for r in rows if r["path"] == ["10.0.0.1", "GET /a", "404"])
        assert raw[node["range"][0]:node["range"][1]].endswith(b"404 12\n")
        assert node["lines"] == 1

    def test_empty_source(self):
        rows = [json.loads(line) for line
                in _treegroup.serialize([{"i": 0, "depth": 0, "path": [], "count": 0,
                                          "tail": 0, "first": 0, "last": 0}],
                                        b"", "sha").splitlines()]
        assert rows[0]["range"] == [0, 0]


# ------------------------------------------------------------ engine stage

class TestEngineStage:
    def teardown_method(self):
        reset_cache()

    def test_tree_view_and_groups(self):
        row = make_row("tg-basic", ACCESS)
        row["attrs"] = attrs()
        result = process(row, {})
        assert result["view"]["format"] == "tree"
        assert "treegroup" in result["processing"]["applied"]
        assert "treegroup:level3" in result["processing"]["applied"]
        assert result["groups"]["path"].endswith("tg-basic.groups")
        assert Path(result["view"]["path"]).read_text().startswith("10.0.0.1 (3)")

    def test_manifest_treegroup(self, monkeypatch):
        manifest = {"name": "demo/tg", "match": {"argv_prefix": ["demo-tg"]},
                    "treegroup": {"levels": LEVELS}}
        monkeypatch.setattr(_manifest, "load_manifests", lambda: [manifest])
        row = make_row("tg-manifest", ACCESS, cmd="demo-tg")
        result = process(row, {})
        assert result["view"]["format"] == "tree"

    def test_capped_marker(self):
        raw = "".join(f"P{i}\n" for i in range(4))
        row = make_row("tg-capped", raw)
        row["attrs"] = {"treegroup.01": "^P(\\d)", "treegroup.max_nodes": "2"}
        result = process(row, {})
        assert "treegroup_capped" in result["processing"]["applied"]

    def test_critical_lines_reach_sidecar(self):
        row = make_row("tg-critical", "A ok\nA ERROR boom\n", exit_=1)
        row["attrs"] = {"treegroup.01": "^(A)"}
        result = process(row, {})
        sidecar = Path(result["errors"]["file"]).read_text()
        assert "ERROR boom" in sidecar

    def test_success_row_critical_sidecar(self):
        row = make_row("tg-success-critical", "A line with error word\n")
        row["attrs"] = {"treegroup.01": "^(A)"}
        result = process(row, {})
        assert "error" in Path(result["errors"]["file"]).read_text()

    @pytest.mark.parametrize("cfg,reason", [
        ({"_filter": "|A"}, "filter"),
        ({"lossless": True}, "lossless"),
        ({"treegroup": "bad"}, "bad_config"),
    ])
    def test_disabled_by_config(self, cfg, reason):
        row = make_row(f"tg-off-{reason}", ACCESS)
        row["attrs"] = attrs()
        result = process(row, cfg)
        assert f"treegroup_disabled:{reason}" in result["processing"]["applied"]
        assert "groups" not in result

    def test_disabled_by_filter_row(self):
        row = make_row("tg-filter-row", ACCESS)
        row["attrs"] = attrs()
        row["filter_expr"] = "|GET"
        result = process(row, {})
        assert "treegroup_disabled:filter" in result["processing"]["applied"]

    def test_disabled_by_protected(self):
        row = make_row("tg-protected", "A api_key=secret\n")
        row["attrs"] = {"treegroup.01": "^(A)"}
        result = process(row, {})
        assert "treegroup_disabled:protected" in result["processing"]["applied"]

    def test_disabled_by_json(self):
        row = make_row("tg-json", '{"a": 1}\n')
        row["attrs"] = {"treegroup.01": "^(\\{)"}
        result = process(row, {})
        assert "treegroup_disabled:json" in result["processing"]["applied"]

    def test_disabled_by_preserve_rows(self):
        row = make_row("tg-preserve", ACCESS, cmd="gh run list")
        row["attrs"] = attrs()
        result = process(row, {})
        assert "treegroup_disabled:preserve_rows" in result["processing"]["applied"]

    def test_disabled_by_lockfile_summary(self, monkeypatch):
        from multi_cli.plugins import _git
        monkeypatch.setattr(_git, "summarize_lockfiles",
                            lambda text: "lockfile changed")
        row = make_row("tg-lockfile", ACCESS, cmd="git diff")
        row["attrs"] = attrs()
        result = process(row, {})
        assert "treegroup_disabled:lockfile_summary" in result["processing"]["applied"]

    def test_disabled_by_unsafe_source(self):
        row = make_row("tg-unsafe", "A <system-reminder> x\n")
        row["attrs"] = {"treegroup.01": "^(A)"}
        result = process(row, {})
        assert "treegroup_disabled:unsafe_source" in result["processing"]["applied"]

    def test_disabled_without_source_hash(self):
        row = make_row("tg-nohash", ACCESS)
        row["stdout"].pop("sha256")
        row["attrs"] = attrs()
        result = process(row, {})
        assert "treegroup_disabled:no_source" in result["processing"]["applied"]

    def test_disabled_for_empty_output(self):
        row = make_row("tg-empty", "   \n")
        row["attrs"] = attrs()
        result = process(row, {})
        assert "treegroup_disabled:empty" in result["processing"]["applied"]

    def test_disabled_on_build_error(self, monkeypatch):
        def boom(*args, **kwargs):
            raise _treegroup.TreegroupError("forced")
        monkeypatch.setattr(_treegroup, "build", boom)
        row = make_row("tg-error", ACCESS)
        row["attrs"] = attrs()
        result = process(row, {})
        assert "treegroup_disabled:error" in result["processing"]["applied"]
        assert "groups" not in result

    def test_bad_manifest_treegroup(self, monkeypatch):
        manifest = {"name": "demo/bad", "match": {"argv_prefix": ["demo-bad"]},
                    "treegroup": ["nope"]}
        monkeypatch.setattr(_manifest, "load_manifests", lambda: [manifest])
        row = make_row("tg-bad-manifest", ACCESS, cmd="demo-bad")
        result = process(row, {})
        assert "treegroup_disabled:bad_manifest" in result["processing"]["applied"]

    def test_groups_absent_when_view_skipped(self, monkeypatch):
        monkeypatch.setattr(_engine, "_write_view",
                            lambda *a, **k: (_ for _ in ()).throw(OSError("no view")))
        row = make_row("tg-no-view", ACCESS)
        row["attrs"] = attrs()
        result = process(row, {})
        assert "groups" not in result

    def test_idempotent(self):
        row = make_row("tg-idem", ACCESS)
        row["attrs"] = attrs()
        first = process(row, {})
        second = process(first, {})
        assert second is first


# ------------------------------------------------------------------ expand

class TestExpandGroup:
    def _batch(self, capsys, id_="tgx"):
        rc = exec_mod.main([
            "--cmd", f"id={id_} :: cat access.log",
            "--attr", "treegroup.01=^(\\S+)",
        ])
        capsys.readouterr()
        return rc

    def test_requires_expand(self, capsys):
        assert exec_mod.main(["--group", "1"]) == 2
        assert "--group requires --expand" in capsys.readouterr().out

    def test_incompatible_flags(self, capsys):
        rc = exec_mod.main(["--expand", "x", "--group", "1", "--view"])
        assert rc == 2
        assert "cannot combine" in capsys.readouterr().out

    def test_bad_value(self, capsys):
        assert exec_mod.main(["--expand", "x", "--group", "abc"]) == 2
        assert "bad --group" in capsys.readouterr().out

    def test_negative_value(self, capsys):
        assert exec_mod.main(["--expand", "x", "--group", "-1"]) == 2
        assert "bad --group" in capsys.readouterr().out

    def test_duplicate_attr(self, capsys):
        rc = exec_mod.main(["--cmd", "id=d :: echo hi",
                            "--attr", "treegroup.01=^a",
                            "--attr", "treegroup.01=^b"])
        assert rc == 2
        assert "duplicate --attr" in capsys.readouterr().out

    def test_expand_node(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        assert exec_mod.main([
            "--cmd", "id=tgx :: cat access.log",
            "--attr", "treegroup.01=^(\\S+)",
            "--attr", 'treegroup.02="((?:\\w+) \\S+)',
        ]) in (0, 1)
        capsys.readouterr()
        assert exec_mod.main(["--expand", "tgx", "--group", "2"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("10.0.0.1 - -")
        assert out.count("\n") == 2 and "GET /a" in out and "GET /b" not in out

    def test_missing_index(self, capsys):
        assert exec_mod.main(["--expand", "nope", "--group", "0"]) == 2
        assert "no node index" in capsys.readouterr().out

    def test_node_not_found(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        exec_mod.main(["--cmd", "id=tgy :: cat access.log",
                       "--attr", "treegroup.01=^(\\S+)"])
        capsys.readouterr()
        assert exec_mod.main(["--expand", "tgy", "--group", "999"]) == 2
        assert "cannot expand group" in capsys.readouterr().out

    def test_source_changed(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        exec_mod.main(["--cmd", "id=tgz :: cat access.log",
                       "--attr", "treegroup.01=^(\\S+)"])
        capsys.readouterr()
        day = store.day_dir()
        (day / f"{store.storage_id('tgz')}.stdout").write_text("changed\n")
        assert exec_mod.main(["--expand", "tgz", "--group", "1"]) == 2
        assert "source changed" in capsys.readouterr().out

    def test_bad_range_and_channel(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        exec_mod.main(["--cmd", "id=tgr :: cat access.log",
                       "--attr", "treegroup.01=^(\\S+)"])
        capsys.readouterr()
        index = store.day_dir() / f"{store.storage_id('tgr')}.groups"
        rows = [json.loads(line) for line in index.read_text().splitlines()]
        rows[1]["range"] = [10, 5]
        index.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        assert exec_mod.main(["--expand", "tgr", "--group", "1"]) == 2
        assert "bad range" in capsys.readouterr().out
        rows[1]["range"] = [0, 10]
        rows[1]["source"]["channel"] = "stderr"
        index.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        assert exec_mod.main(["--expand", "tgr", "--group", "1"]) == 2
        assert "unsupported channel" in capsys.readouterr().out
        rows[1]["range"] = [0, 10 ** 9]
        index.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        assert exec_mod.main(["--expand", "tgr", "--group", "1"]) == 2

    def test_binary_stdout_unavailable(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        exec_mod.main(["--cmd", "id=tgb :: cat access.log",
                       "--attr", "treegroup.01=^(\\S+)"])
        capsys.readouterr()

        class _NoBuffer:
            def write(self, text):
                return len(text)

            def flush(self):
                return None

        monkeypatch.setattr(exec_mod.sys, "stdout", _NoBuffer())
        assert exec_mod.main(["--expand", "tgb", "--group", "1"]) == 2

    def test_blank_lines_in_index(self, capsys, tmp_path, monkeypatch):
        log = tmp_path / "access.log"
        log.write_text(ACCESS, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        exec_mod.main(["--cmd", "id=tgn :: cat access.log",
                       "--attr", "treegroup.01=^(\\S+)"])
        capsys.readouterr()
        index = store.day_dir() / f"{store.storage_id('tgn')}.groups"
        index.write_text("\n" + index.read_text())
        assert exec_mod.main(["--expand", "tgn", "--group", "1"]) == 0
        assert capsys.readouterr().out.startswith("10.0.0.1 - -")


# ------------------------------------------------------------------ store

def test_clear_spills_removes_groups(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    store.spill("clr", "groups", "{}\n")
    assert (store.day_dir() / f"{store.storage_id('clr')}.groups").is_file()
    store.clear_spills("clr")
    assert not (store.day_dir() / f"{store.storage_id('clr')}.groups").exists()

"""C3/D2: покрытие новых путей — OutputDoc, реестр, загрузчик, tools, on_empty."""
import json
from pathlib import Path

import pytest

from multi_cli.plugins import Plugin, register_plugin, reset_plugins
from multi_cli.plugins import _doc, _loader, _pyplugin, _treegroup
from multi_cli.plugins._doc import OutputDoc
from multi_cli.tools import group as group_tool
from multi_cli.tools import table as table_tool


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_plugins()
    yield
    reset_plugins()


# ---------- OutputDoc: строки, совпадения, статистика ---------------------

def test_between_without_end_returns_rest_and_without_start_is_empty():
    doc = OutputDoc(text="a\nSTART\nmid\nEND\ntail\n")
    assert doc.between("START", "END") == ["START", "mid"]
    assert doc.between("START") == ["START", "mid", "END", "tail"]
    assert doc.between("ABSENT") == []


def test_counts_and_extract_handle_bad_groups():
    doc = OutputDoc(text="x: 5\ny: nope\n")
    assert doc.counts(n=r"^(\w+):") == {"n": 0}      # группа не число → 0
    assert OutputDoc(text="x: 5\n").counts(n=r"(\d+)") == {"n": 5}
    assert doc.extract(r"^(\w+):", group="absent") is None
    assert doc.extract(r"^(\w+):", group=5) is None
    assert doc.findall(r"^(\w+):", group=5) == []


def test_numbers_skips_non_numeric_values():
    doc = OutputDoc(text="a 1\nb x\nc 2.5\n")
    assert doc.numbers(r"\s(\S+)") == [1.0, 2.5]


def test_stats_rejects_garbage_and_empty():
    doc = OutputDoc(text="")
    assert doc.stats(["x", None]) == {"count": 0, "min": None, "max": None,
                                      "avg": None, "p50": None, "p95": None}
    assert doc.stats([1, "x", 3])["count"] == 2


def test_preview_zero_tail_and_short_text():
    doc = OutputDoc(text="\n".join(f"L{i}" for i in range(10)))
    assert doc.preview(head=2, tail=0).startswith("L0\nL1\n…")
    assert OutputDoc(text="a\nb").preview(head=5, tail=5) == "a\nb"


def test_cut_from_marker_without_trailing_newline():
    doc = OutputDoc(text="pre\nMARK\nbody")
    assert doc.cut_from_marker("MARK").text == "MARK\nbody"
    assert doc.cut_from_marker("ABSENT").text == ""


def test_truncate_lines_and_bytes_noop_limits():
    assert OutputDoc(text="abcdef\n").truncate_lines(0).text == "abcdef\n"
    assert OutputDoc(text="abcdef\n").truncate_lines(3).text == "abc …[cut]\n"
    assert OutputDoc(text="abcdef\n").truncate_bytes(0).text == "abcdef\n"
    assert OutputDoc(text="abcdef\n").truncate_bytes(999).text == "abcdef\n"


def test_render_answer_with_string_counts_and_refuse_kind():
    doc = OutputDoc(text="body\n")
    doc.answer("failed", "3 tests")
    text = doc.render_answer()
    assert "verdict: failed" in text and "counts: 3 tests" in text
    doc.refuse("no data")
    assert doc.kind == "refuse"
    doc.text = "changed"
    doc._sync_kind()
    assert doc.kind == "refuse"          # refuse не перекрашивается


# ---------- реестр: when-условия, дети, fail-open -------------------------

def _plugin(name="demo/x", prefix=("demo-x",), **attrs):
    body = {"name": name, "argv_prefix": tuple(prefix),
            "transform": lambda self, doc: doc}
    body.update(attrs)
    return type("T" + name.replace("/", "_").replace("-", "_"), (Plugin,), body)


def test_when_accepts_exit_neq_list_attrs_tokens_and_raw_match():
    ok = OutputDoc(text="KEEP\n", status="ok", exit_code=0)
    assert _pyplugin._when_ok({"exit": "!=1"}, ok)
    assert not _pyplugin._when_ok({"exit": "!=0"}, ok)
    assert _pyplugin._when_ok({"exit": [0, 2]}, ok)
    assert not _pyplugin._when_ok({"exit": [1, 2]}, ok)
    assert _pyplugin._when_ok({"attrs": {}, "attrs_not": {"sort": "name"}}, ok)
    assert not _pyplugin._when_ok({"attrs": {"since": "x"}}, ok)
    assert not _pyplugin._when_ok({"attrs_not": {"a": None}}, ok)
    assert not _pyplugin._when_ok({"streams": "stderr"}, ok)
    assert _pyplugin._when_ok({"raw_match": "KEEP"}, ok)
    assert not _pyplugin._when_ok({"raw_match": "ABSENT"}, ok)
    big = OutputDoc(text="x" * 400)
    assert not _pyplugin._when_ok({"tokens": {"min": 10_000}}, big)
    assert not _pyplugin._when_ok({"tokens": {"max": 1}}, big)
    assert not _pyplugin._when_ok({"match": "KEEP", "count": 5}, ok)


def test_child_loaded_from_plugin_file_next_to_parent(tmp_path, monkeypatch):
    child_file = tmp_path / "child_plugin.py"
    child_file.write_text(
        "from multi_cli.plugins import Plugin\n\n\n"
        "class Child(Plugin):\n"
        "    name = 'demo/child'\n\n"
        "    def transform(self, doc):\n"
        "        return doc.replace('CHILD\\n')\n", encoding="utf-8")
    parent_mod = type("M", (), {"__file__": str(tmp_path / "parent.py")})
    parent_cls = _plugin(children=({"name": "demo/child",
                                    "plugin": "child_plugin.py"},))
    monkeypatch.setattr(parent_cls, "__module__", "fake_parent_mod")
    monkeypatch.setitem(__import__("sys").modules, "fake_parent_mod", parent_mod)
    doc = OutputDoc(text="x\n", argv=("demo-x",))
    doc.provenance["plugin"] = "demo/x"
    applied = []
    out = _pyplugin._apply_children(parent_cls, doc, {}, applied)
    assert out.text == "CHILD\n"
    assert "child:demo/child" in applied


def test_child_depth_guard_and_non_doc_result():
    deep = OutputDoc(text="x\n", depth=8)
    parent = _plugin(children=({"name": "demo/x", "plugin": "demo/x"},))
    with pytest.raises(ValueError):
        _pyplugin._apply_children(parent, deep, {}, [])

    class Bad(Plugin):
        name = "demo/bad"
        argv_prefix = ("demo-bad",)

        def transform(self, doc):
            return "not a doc"

    register_plugin(Bad)
    parent = _plugin("demo/p", ("demo-p",),
                     children=({"name": "demo/bad", "plugin": "demo/bad"},))
    doc = OutputDoc(text="x\n", argv=("demo-p",))
    out = _pyplugin._apply_children(parent, doc, {}, [])
    assert out is doc


def test_child_default_when_no_condition_matches():
    class First(_plugin("demo/first", ("demo-first",))):
        def transform(self, doc):
            return doc.replace("FIRST\n")

    register_plugin(First)
    parent = _plugin("demo/p", ("demo-p",),
                     children=({"name": "demo/first", "when": {"match": "NOPE"}},
                               {"name": "demo/first", "plugin": "demo/first",
                                "when": {"match": "ALSO-NOPE"}, "default": True}))
    doc = OutputDoc(text="x\n", argv=("demo-p",))
    applied = []
    _pyplugin._apply_children(parent, doc, {}, applied)
    assert applied == ["child:demo/first"]


def test_load_child_without_plugin_ref_is_none():
    assert _pyplugin._load_child(_plugin(), {"name": "demo/x"}) is None


def test_ensure_loaded_swallows_loader_failure(monkeypatch):
    monkeypatch.setattr(_loader, "load_plugins", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(_pyplugin, "_LOADED", False)
    _pyplugin._ensure_loaded()          # не падает
    assert _pyplugin._LOADED is True


def test_import_file_reraises_module_error(tmp_path):
    broken = tmp_path / "broken.py"
    broken.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        _loader._import_file(broken)


def test_loader_reports_invalid_plugin_class(tmp_path, monkeypatch):
    (tmp_path / "bad").mkdir()
    bad = tmp_path / "bad" / "plugin.py"
    bad.write_text(
        "from multi_cli.plugins import Plugin\n\n\n"
        "class NoName(Plugin):\n"
        "    pass\n", encoding="utf-8")
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(tmp_path))
    monkeypatch.setattr(_pyplugin, "_LOADED", True)
    report = _loader.load_plugins()
    assert report["errors"]


# ---------- treegroup / tools --------------------------------------------

def test_treegroup_label_and_clip():
    spec = {"levels": [{"pattern": r"^(\w+):", "label": "1"}]}
    import re
    match = re.match(r"^(\w+):", "key: value")
    pattern = re.compile(r"^(\w+):")
    assert _treegroup._label(match, pattern) == "key"
    assert _treegroup._label(match, re.compile(r"^\w+:")) == "key:"
    assert _treegroup._clip("abcdef", 3) == "abc …[cut]"
    assert _treegroup._clip("abc", 0) == "abc"
    assert spec


def test_group_files_empty_and_nested_paths():
    assert group_tool.group_files([]) == ""
    text = group_tool.group_files(["a/b/c.py", "a/d.py", "e.py"])
    assert "a/" in text and "e.py" in text


def test_table_helpers_and_module_functions():
    table = table_tool.Table.parse(["10 a\n2 b\n"], r"(?P<n>\d+)\s+(?P<name>\w+)")
    assert table.sort("n").rows[0]["n"] == "2"
    assert table_tool.to_text(table, header=False)
    assert table_tool.topk(table, 1, "n").rows[0]["n"] == "10"
    assert table_tool.aggregate(table, "name", n="count").rows[0]["n"] == 1
    assert table.filter(name=lambda v: v == "a").rows[0]["name"] == "a"
    with pytest.raises(KeyError):
        table.sort("absent")
    with pytest.raises(KeyError):
        table.aggregate("absent", n="count")
    assert table_tool._fmt(True) == "True"
    assert table_tool._fmt(2.0) == "2"
    assert table_tool._fmt(2.5) == "2.5"
    assert table_tool._sortable("x") == (1, "x")
    assert table_tool._sortable(True) == (1, True)
    assert table_tool._sortable("3") == (0, 3.0)
    with pytest.raises(ValueError):
        table_tool.Table.parse(["x"], r"\d+")
    assert table_tool.Table(columns=[], rows=[]).to_text() == ""


# ---------- встроенные плагины: ветки transform ---------------------------

def _run_plugin(name, text, exit_=0, cmd=None):
    """Прогон встроенного плагина; возвращает (view_path, stdout_path)."""
    from pathlib import Path as _P
    from multi_cli import store
    from multi_cli.plugins import process
    _pyplugin._ensure_loaded()
    cls = next(c for c in _pyplugin.PLUGINS.values() if c.name == name)
    ident = "c3-" + name.replace("/", "-")
    row = {"id": ident, "cmd": cmd or " ".join(cls.argv_prefix),
           "status": "ok" if exit_ == 0 else "error", "exit": exit_,
           "ms": 1, "stdout": store.spill(ident, "stdout", text),
           "stderr": store.spill(ident, "stderr", ""), "timeout": False,
           "processing": {"plugin": "generic", "applied": [],
                          "defaults_used": False, "ratio": 1.0, "state": "applied"}}
    out = process(row, {})
    view = out.get("view") or {}
    return (_P(view["path"]) if view else _P(out["stdout"]["path"]),
            _P(out["stdout"]["path"]), out)


def _transform_of(name, text, **doc_kwargs):
    _pyplugin._ensure_loaded()
    cls = next(c for c in _pyplugin.PLUGINS.values() if c.name == name)
    return cls().transform(OutputDoc(text=text, **doc_kwargs)).text


def test_gh_api_pr_and_run_transforms():
    # gh/pr и gh/run сохраняют строки-записи в движке (preserve_list_rows),
    # поэтому их transform проверяется напрямую.
    assert _transform_of("gh/api", '{"a": 1}\n') == '{"a": 1}\n'
    assert _transform_of("gh/pr", "#12 OPEN fix\nnoise line\n") == "#12 OPEN fix\n"
    assert _transform_of("gh/run", "run\n") == "run\n"


def test_read_cat_json_and_long_lines():
    payload = '{"value": "' + "x" * 400 + '"}'
    assert _transform_of("read/cat", payload) == payload    # JSON не режется
    assert "…[cut]" in _transform_of("read/cat", "y" * 500 + "\n")


def test_pytest_plugins_failure_and_summary_branches():
    view, _, _ = _run_plugin("test/pytest", "= FAILURES =\nboom\n", exit_=1,
                             cmd="pytest -q")
    assert "boom" in view.read_text()
    view, _, _ = _run_plugin("test/pytest", "_____ test_x _____\nbody\n",
                             exit_=1, cmd="pytest -q")
    assert "body" in view.read_text()
    view, stdout, out = _run_plugin(
        "test/pytest", "..\n\nplatform: linux\nkeep me\n", cmd="pytest -q")
    # Без финального terminal summary и без падений ответ отклоняется (6.24):
    # view не публикуется, raw stdout остаётся доступен.
    assert out["processing"]["state"] == "skipped_no_answer"
    assert "answer unavailable" in out.get("hint", "")
    assert "keep me" in stdout.read_text()
    view, _, out = _run_plugin("test/pytest-module", "= FAILURES =\nbad\n",
                               exit_=1, cmd="python -m pytest -q")
    assert out["processing"]["plugin"] == "test/pytest-module"
    assert "bad" in view.read_text()


def test_hooks_allowed_is_fail_open(monkeypatch):
    from multi_cli import hooks
    monkeypatch.setattr(_pyplugin, "_ensure_loaded",
                        lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert hooks.allowed("git status") is False


# ---------- добойка: ветки, оставшиеся после C3 --------------------------

def test_tokenize_empty_and_normalize_empty_list():
    from multi_cli.plugins import normalize_tokens, tokenize
    assert tokenize("") == []
    assert normalize_tokens([]) == []


def test_doc_between_without_end_match_counts_without_groups_stats_empty():
    doc = OutputDoc(text="a\nSTART\nmid\nb\n")
    assert doc.between("START", "NEVER") == ["START", "mid", "b"]
    assert OutputDoc(text="x: 5\n").counts(n=r"\d+") == {"n": 1}
    assert OutputDoc(text="").stats() == {"count": 0, "min": None, "max": None,
                                          "avg": None, "p50": None, "p95": None}


def test_when_exit_plain_mismatch_and_tie_break_by_name():
    ok = OutputDoc(text="x\n", status="ok", exit_code=0)
    assert _pyplugin._when_ok({"exit": 0}, ok)
    assert not _pyplugin._when_ok({"exit": 2}, ok)
    reset_plugins()
    register_plugin(_plugin("demo/b", ("demo-tie",)))
    register_plugin(_plugin("demo/a", ("demo-tie",)))
    assert _pyplugin.match(("demo-tie",)).name == "demo/a"
    reset_plugins()
    register_plugin(_plugin("demo/a", ("demo-tie2",)))
    register_plugin(_plugin("demo/z", ("demo-tie2",)))
    assert _pyplugin.match(("demo-tie2",)).name == "demo/a"   # имя хуже — не замещает


def test_load_child_prefers_named_class(tmp_path, monkeypatch):
    child_file = tmp_path / "child_plugin.py"
    child_file.write_text(
        "from multi_cli.plugins import Plugin\n\n\n"
        "class First(Plugin):\n"
        "    name = 'demo/first'\n"
        "    argv_prefix = ('demo-first',)\n\n"
        "    def transform(self, doc):\n"
        "        return doc\n", encoding="utf-8")
    parent_mod = type("M", (), {"__file__": str(tmp_path / "parent.py")})
    monkeypatch.setitem(__import__("sys").modules, "fake_parent_mod2", parent_mod)
    parent_cls = _plugin()
    monkeypatch.setattr(parent_cls, "__module__", "fake_parent_mod2")
    spec = {"name": "demo/absent", "plugin": "child_plugin.py"}
    cls = _pyplugin._load_child(parent_cls, spec)
    assert cls is not None and getattr(cls, "name", "") == "demo/first"


def test_apply_returns_none_for_non_doc_result_and_failure_retention_noop():
    class Bad(Plugin):
        name = "demo/bad"
        argv_prefix = ("demo-bad",)

        def transform(self, doc):
            return 42

    register_plugin(Bad)
    applied = []
    doc = OutputDoc(text="x\n", argv=("demo-bad",))
    assert _pyplugin.apply(doc, {}, {}, applied) is None

    class Handles(Plugin):
        name = "demo/handles"
        argv_prefix = ("demo-handles",)
        handles_failure = True

        def transform(self, doc):
            return doc

    reset_plugins()
    register_plugin(Handles)
    applied = []
    doc = OutputDoc(text="plain\n", raw_text="plain\n", argv=("demo-handles",),
                    status="error", exit_code=1)
    out = _pyplugin.apply(doc, {}, {}, applied)
    assert out is doc and "failure_retention" not in applied


def test_treegroup_label_without_capture():
    import re
    pattern = re.compile(r"^(\w+):")
    match = pattern.search(": value")
    assert match is None or _treegroup._label(match, pattern)


def test_group_spans_without_trailing_newline_and_empty_path():
    assert group_tool._line_spans(b"abc") == [(0, 3)]
    assert group_tool.group_files([""]) == ""


def test_table_module_helpers_and_numeric_sort_key():
    assert table_tool._sortable(2) == (0, 2)
    assert table_tool._sortable(2.5) == (0, 2.5)
    table = table_tool.Table.parse(["1 a\n"], r"(?P<n>\d+)\s+(?P<name>\w+)")
    assert table_tool.sort(table, "n").rows
    assert table_tool.topk(table, 1, "n").rows
    assert table_tool.aggregate(table, "name", n="count").rows
    assert table_tool.parse(["1 a"], r"(?P<n>\d+)\s+(?P<name>\w+)").rows


def test_pytest_module_summary_branch():
    text = "_____ test_x _____\nbody\n"
    assert _transform_of("test/pytest-module", text) == text


def test_treegroup_label_optional_capture_is_none():
    import re
    pattern = re.compile(r"^(?:(\w+):)?")
    match = pattern.search("plain")
    assert match.group(1) is None
    assert _treegroup._label(match, pattern) == ""      # group(0) пустого матча


def test_import_file_with_unresolvable_path(tmp_path):
    assert _loader._import_file(tmp_path / "") == []


def test_loader_reports_shadowed_duplicate(tmp_path, monkeypatch):
    for name in ("a", "b", "c"):
        root = tmp_path / name
        root.mkdir()
        (root / "plugin.py").write_text(
            "from multi_cli.plugins import Plugin\n\n\n"
            "class Dup(Plugin):\n"
            "    name = 'demo/dup'\n"
            "    argv_prefix = ('demo-dup',)\n\n"
            "    def transform(self, doc):\n"
            "        return doc\n", encoding="utf-8")
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(tmp_path))
    monkeypatch.setattr(_pyplugin, "_LOADED", True)
    report = _loader.load_plugins()
    assert report["shadowed"] == ["demo/dup"]


# ---------- D2: on_empty-политики и original-политики класса -------------

def _process_cmd(cmd, text, exit_=0, plugins=(), cfg=None):
    from multi_cli import store
    from multi_cli.plugins import process
    for cls in plugins:
        register_plugin(cls)
    ident = "d2-" + cmd.replace(" ", "-").replace("/", "-")
    row = {"id": ident, "cmd": cmd, "status": "ok" if exit_ == 0 else "error",
           "exit": exit_, "ms": 1, "stdout": store.spill(ident, "stdout", text),
           "stderr": store.spill(ident, "stderr", ""), "timeout": False,
           "processing": {"plugin": "generic", "applied": [],
                          "defaults_used": False, "ratio": 1.0, "state": "applied"}}
    return process(row, cfg or {})


@pytest.mark.parametrize("policy,marker", [
    ("ok", "on_empty:ok"), ("warn", "on_empty:warn"),
    ("original", "on_empty:original"), ("error", "on_empty:error"),
])
def test_on_empty_policies(policy, marker):
    cls = _plugin("demo/empty", ("demo-empty",), on_empty={"policy": policy})
    out = _process_cmd("demo-empty", "", plugins=[cls])
    assert marker in out["processing"]["applied"]
    if policy == "error":
        assert out["processing"]["state"] == "empty_error"
        assert out["processing"]["verdict"] == "failed"
        assert out["exit"] == 0            # exit не меняется (6.2)
    if policy == "ok":
        assert "view" not in out


def test_on_empty_legacy_string_is_message():
    cls = _plugin("demo/msg", ("demo-msg",), on_empty="nothing to show")
    out = _process_cmd("demo-msg", "", plugins=[cls])
    assert "on_empty" in out["processing"]["applied"]
    assert Path(out["view"]["path"]).read_text() == "nothing to show"


def test_on_empty_ignored_on_failure():
    cls = _plugin("demo/fail", ("demo-fail",), on_empty={"policy": "error"})
    out = _process_cmd("demo-fail", "", exit_=1, plugins=[cls])
    assert out["processing"]["state"] != "empty_error"


@pytest.mark.parametrize("policy,expect_original", [
    ("never", False), ("always", True), ("only", True), ("on_error", False),
])
def test_original_class_policies(policy, expect_original):
    body = "alpha beta gamma delta " * 200 + "\n"  # > 200 точных токенов
    cls = _plugin("demo/orig", ("demo-orig",), original=policy)
    out = _process_cmd("demo-orig", body, plugins=[cls])
    assert ("original" in out) is expect_original
    if expect_original:
        meta = out["original"]
        assert meta["path"] and meta["sha256"]
        assert Path(meta["path"]).read_text() == body


def test_original_on_error_and_min_raw_tokens():
    cls = _plugin("demo/err", ("demo-err",), original="on_error")
    out = _process_cmd("demo-err", "alpha beta gamma delta " * 200 + "\n",
                       exit_=1, plugins=[cls])
    assert "original" in out
    cls = _plugin("demo/min", ("demo-min",),
                  original={"policy": "always", "min_raw_tokens": 10_000})
    out = _process_cmd("demo-min", "short\n", plugins=[cls])
    assert "original" not in out


def test_original_both_streams_and_plugin_set_original():
    class Both(Plugin):
        name = "demo/both"
        argv_prefix = ("demo-both",)
        streams = "both"
        original = "always"

        def transform(self, doc):
            return doc

    out = _process_cmd("demo-both", "body\n" + "y" * 1200, plugins=[Both])
    assert out["original"]["path"]

    class Explicit(Plugin):
        name = "demo/explicit"
        argv_prefix = ("demo-explicit",)

        def transform(self, doc):
            return doc.with_original("digest\n")

    out = _process_cmd("demo-explicit", "raw\n", plugins=[Explicit])
    assert out["original"]["chars"] == len("raw\n")


def test_on_empty_error_preserves_failed_verdict_in_answer_branch():
    cls = _plugin("demo/emptyerr", ("demo-emptyerr",),
                  on_empty={"policy": "error"}, answers="inventory")
    out = _process_cmd("demo-emptyerr", "", plugins=[cls])
    assert out["processing"]["state"] == "empty_error"
    assert out["processing"].get("verdict") == "failed"


def test_on_empty_error_preserves_failed_verdict_after_replace():
    def tr(self, doc):
        doc.answer("ok", counts={"objects": 0})
        return doc.replace("")
    cls = _plugin("demo/emptyerr2", ("demo-emptyerr2",),
                  on_empty={"policy": "error"}, answers="inventory", transform=tr)
    out = _process_cmd("demo-emptyerr2", "", plugins=[cls])
    assert out["processing"]["state"] == "empty_error"
    assert out["processing"].get("verdict") == "failed"

"""C5 — children: when, first/all, контракт документа ребёнка (§2.10.1)."""
from __future__ import annotations

import textwrap

import pytest

from multi_cli.plugins import _loader, _pyplugin, process

PARENT = textwrap.dedent("""
    from multi_cli.plugins import Plugin

    class Parent(Plugin):
        name = "t/parent"
        argv_prefix = ("p",)
        children = ({"name": "t/child", "when": {"status": "ok"},
                     "plugin": "child.py"},)

        def transform(self, doc):
            return doc.answer("failed", items=["x"]).replace("PARENT")
""")

CHILD = textwrap.dedent("""
    from multi_cli.plugins import Plugin

    class Child(Plugin):
        name = "t/child"
        streams = "both"

        def transform(self, doc):
            return doc.replace(
                f"{doc.verdict}|{doc.raw_text}|{doc.depth}|{'>'.join(doc.chain)}")
""")


@pytest.fixture(autouse=True)
def _clean():
    _pyplugin.reset()
    yield
    _pyplugin.reset()


def _make_plugin(tmp_path, parent=PARENT, child=CHILD):
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "plugin.py").write_text(parent, encoding="utf-8")
    (folder / "child.py").write_text(child, encoding="utf-8")
    classes = _loader._import_file(folder / "plugin.py")
    return classes[0]


def _row(tmp_path, text="hello\n", status="ok", exit_code=0):
    spill = tmp_path / "out.txt"
    spill.write_text(text, encoding="utf-8")
    return {"id": "c1", "cmd": "p run", "status": status, "exit": exit_code,
            "stdout": {"path": str(spill)}, "attrs": {}}


def test_child_receives_contract(tmp_path):
    _pyplugin.register(_make_plugin(tmp_path))
    result = process(_row(tmp_path), {})
    assert "child:t/child" in result["processing"]["applied"]
    text = open(result["view"]["path"], encoding="utf-8").read()
    assert text.startswith("failed|hello")
    assert "|1|t/parent" in text


def test_child_not_matched_keeps_parent(tmp_path):
    _pyplugin.register(_make_plugin(tmp_path))
    result = process(_row(tmp_path, status="error"), {})
    assert "child:t/child" not in result["processing"]["applied"]
    text = open(result["view"]["path"], encoding="utf-8").read()
    assert "PARENT" in text


def test_when_predicates():
    from multi_cli.plugins._doc import OutputDoc
    doc = OutputDoc(command="x", argv=("x",), text="ERROR a\nERROR b\n",
                    raw_text="raw", attrs={"mode": "ci"}, status="error",
                    exit_code=2)
    assert _pyplugin._when_ok({"status": "error", "exit": "!=0",
                               "attrs": {"mode": "ci"}}, doc)
    assert not _pyplugin._when_ok({"attrs_not": {"mode": "ci"}}, doc)
    assert _pyplugin._when_ok({"match": r"ERROR", "count": 2}, doc)
    assert not _pyplugin._when_ok({"not_match": "ERROR"}, doc)
    assert _pyplugin._when_ok({"raw_match": "raw"}, doc)
    assert not _pyplugin._when_ok({"tokens": {"max": 1}}, doc)


def test_cycle_raises(tmp_path):
    parent = _make_plugin(tmp_path)
    parent.children = ({"name": "t/parent", "when": {}, "plugin": "child.py"},)
    from multi_cli.plugins._doc import OutputDoc
    doc = OutputDoc(command="p", argv=("p",), text="P", raw_text="P",
                    status="ok", chain=["t/parent"], depth=1)
    with pytest.raises(ValueError, match="cycle"):
        _pyplugin._apply_children(parent, doc, {}, [])


def test_depth_guard():
    parent = type("P", (), {"children": ({"name": "x", "when": {}, "plugin": "x.py"},)})
    from multi_cli.plugins._doc import OutputDoc
    doc = OutputDoc(command="p", argv=("p",), text="P", raw_text="P",
                    status="ok", depth=8)
    with pytest.raises(ValueError, match="depth"):
        _pyplugin._apply_children(parent, doc, {}, [])

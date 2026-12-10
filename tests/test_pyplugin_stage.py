"""A3/A4 — стадия Python-плагина в движке: матч, transform, guard, fail-open."""
from __future__ import annotations

import pytest

from multi_cli.plugins import _pyplugin, process
from multi_cli.plugins._doc import OutputDoc


class Upper:
    name = "test/upper"
    argv_prefix = ("mytool",)

    def transform(self, doc):
        return doc.replace(doc.text.upper())


class Boom:
    name = "test/boom"
    argv_prefix = ("boom",)

    def transform(self, doc):
        raise RuntimeError("boom")


class Longer:
    name = "test/longer"
    argv_prefix = ("mytool", "run")

    def transform(self, doc):
        return doc.replace("LONGER")


@pytest.fixture(autouse=True)
def _clean_registry():
    _pyplugin.reset()
    yield
    _pyplugin.reset()


def _doc(argv=("mytool", "run"), text="hello world"):
    return OutputDoc(command=" ".join(argv), argv=argv, text=text,
                     raw_text=text)


def test_register_requires_prefix():
    with pytest.raises(ValueError, match="argv_prefix"):
        _pyplugin.register(type("NoPrefix", (), {"name": "x"}))


def test_match_prefers_longest_prefix():
    _pyplugin.register(Upper)
    _pyplugin.register(Longer)
    assert _pyplugin.match(("mytool", "run")) is Longer
    assert _pyplugin.match(("mytool", "other")) is Upper
    assert _pyplugin.match(("other",)) is None


def test_apply_transform_and_marker():
    _pyplugin.register(Upper)
    applied: list[str] = []
    doc = _pyplugin.apply(_doc(), cfg={}, pcfg={}, applied=applied)
    assert doc is not None and doc.text == "HELLO WORLD"
    assert doc.provenance["plugin"] == "test/upper"
    assert applied == ["plugin:test/upper"]


def test_apply_no_match_returns_none():
    applied: list[str] = []
    assert _pyplugin.apply(_doc(argv=("other",)), {}, {}, applied) is None
    assert applied == []


def test_apply_fail_open():
    _pyplugin.register(Boom)
    applied: list[str] = []
    doc = _pyplugin.apply(_doc(argv=("boom",)), {}, {}, applied)
    assert doc is None
    assert applied == ["plugin_error:RuntimeError"]


def test_apply_input_guard():
    _pyplugin.register(Upper)
    applied: list[str] = []
    doc = _pyplugin.apply(_doc(text="x" * 100), {}, {"max_input_bytes": 10},
                          applied)
    assert doc is None
    assert applied == ["skipped_plugin_input"]


def test_build_doc_fields():
    row = {"id": "r1", "cmd": "mytool run", "status": "error", "exit": 2,
           "attrs": {"mode": "ci"},
           "stdout": {"path": "/tmp/o"}, "stderr": {"path": "/tmp/e"}}
    doc = _pyplugin.build_doc(row, "text", "orig", "err", {}, {"budget_tokens": 7})
    assert doc.argv == ("mytool", "run")
    assert doc.attrs == {"mode": "ci"}
    assert doc.status == "error" and doc.exit_code == 2
    assert doc.streams == "both"
    assert doc.budget_tokens == 7
    assert doc.settings["stdout_path"] == "/tmp/o"
    assert doc.raw_text == "orig" and doc.stderr_text == "err"


def test_engine_stage_integration(tmp_path):
    spill = tmp_path / "out.txt"
    # Плагин обязан уменьшить вывод: иначе ratio-gate не публикует view.
    spill.write_text("hello world\n" + "noise line\n" * 40, encoding="utf-8")
    row = {"id": "int1", "cmd": "mytool run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    class Shrink(Upper):
        name = "test/shrink"
        argv_prefix = ("mytool",)

        def transform(self, doc):
            return doc.replace("HELLO WORLD\n")

    _pyplugin.register(Shrink)
    result = process(row, {})
    assert "plugin:test/shrink" in result["processing"]["applied"]
    view_text = open(result["view"]["path"], encoding="utf-8").read()
    assert view_text == "HELLO WORLD\n"


def test_engine_stage_skipped_by_guard(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("hello world\n", encoding="utf-8")
    row = {"id": "int2", "cmd": "mytool run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    _pyplugin.register(Upper)
    result = process(row, {"plugins": {"test/upper": {"max_input_bytes": 5}}})
    assert "skipped_plugin_input" in result["processing"]["applied"]
    assert "plugin:test/upper" not in result["processing"]["applied"]

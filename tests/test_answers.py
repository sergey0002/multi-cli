"""C4 — контракт ответа: render_answer (6.19) и view.format=answer (6.24)."""
from __future__ import annotations

import pytest

from multi_cli.plugins import Plugin, process
from multi_cli.plugins import _pyplugin
from multi_cli.plugins._doc import OutputDoc


class Answerer(Plugin):
    name = "test/answer"
    argv_prefix = ("ans",)
    answers = "verdict_failures"

    def transform(self, doc):
        return doc.answer("failed", counts={"failed": 1, "passed": 2},
                          items=["test_x boom"], where=doc.where("view"))


class Silent(Plugin):
    name = "test/silent"
    argv_prefix = ("sil",)
    answers = "locations"

    def transform(self, doc):
        return doc  # объявил вопрос, но формат неоднозначен — отказ (6.24)


@pytest.fixture(autouse=True)
def _clean():
    _pyplugin.reset()
    yield
    _pyplugin.reset()


def test_render_answer_canonical():
    doc = OutputDoc(text="x", raw_text="x")
    doc.answer("ok", counts={"passed": 3}, items=["a", "b"],
               where={"view": "/v", "full": "/f"})
    text = doc.render_answer()
    lines = text.splitlines()
    assert lines[0] == "verdict: ok"
    assert lines[1] == "counts: passed=3"
    assert lines[2] == "items: 2"
    assert lines[3] == "item: a" and lines[4] == "item: b"
    assert lines[5] == "where: full=/f view=/v"


def test_render_answer_none_and_omitted():
    doc = OutputDoc(text="x", raw_text="x")
    doc.answer("empty")
    lines = doc.render_answer().splitlines()
    assert lines == ["verdict: empty", "counts: none", "items: none",
                     "where: none"]

    doc2 = OutputDoc(text="x", raw_text="x")
    doc2.answer("failed", items=[f"item{i}" for i in range(25)])
    text = doc2.render_answer(max_items=3)
    assert "items: 3" in text
    assert "omitted: 22" in text


def test_render_answer_line_limit():
    doc = OutputDoc(text="x", raw_text="x")
    doc.answer("failed", items=[f"item{i}" for i in range(50)])
    lines = doc.render_answer(max_items=20, max_lines=10).splitlines()
    assert len(lines) == 10
    assert lines[-1].startswith("where:")
    assert any(ln.startswith("omitted:") for ln in lines)


def test_engine_answer_view(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("1 failed\n" * 40, encoding="utf-8")
    row = {"id": "a1", "cmd": "ans run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    _pyplugin.register(Answerer)
    result = process(row, {})
    assert result["view"]["format"] == "answer"
    text = open(result["view"]["path"], encoding="utf-8").read()
    assert text.startswith("verdict: failed")
    assert "counts: failed=1 passed=2" in text
    assert "item: test_x boom" in text


def test_engine_skipped_no_answer(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("1 failed\n", encoding="utf-8")
    row = {"id": "a2", "cmd": "sil run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    _pyplugin.register(Silent)
    result = process(row, {})
    assert result["processing"]["state"] == "skipped_no_answer"
    assert "view" not in result
    assert "answer unavailable" in result.get("hint", "")


def test_answer_larger_than_digest_keeps_digest(tmp_path):
    """Ответ больше digest'а — публикуется digest (6.20: ответ не должен
    проигрывать по содержанию); заменять более полный текст усечённым нельзя."""
    spill = tmp_path / "out.txt"
    spill.write_text("1 failed\n", encoding="utf-8")
    row = {"id": "a3", "cmd": "ans run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    _pyplugin.register(Answerer)
    result = process(row, {})
    assert "answer_kept_digest" in result["processing"]["applied"]
    assert (result.get("view") or {}).get("format") != "answer"


def test_engine_publishes_counts_in_row(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("1 failed\n" * 40, encoding="utf-8")
    row = {"id": "a2", "cmd": "ans run", "status": "ok", "exit": 0,
           "stdout": {"path": str(spill)}, "attrs": {}}
    _pyplugin.register(Answerer)
    out = process(row, {})
    assert out["processing"].get("verdict") == "failed"
    assert out["processing"].get("counts") == {"failed": 1, "passed": 2}


def test_engine_answer_without_counts_no_row_counts(tmp_path):
    class NoCounts(Plugin):
        name = "test/nocounts"
        argv_prefix = ("nocounts",)
        answers = "inventory"
        def transform(self, doc):
            return doc.answer("ok")
    class ReplaceNoCounts(Plugin):
        name = "test/replnc"
        argv_prefix = ("replnc",)
        answers = "inventory"
        def transform(self, doc):
            doc.answer("ok")
            return doc.replace("digest\n")
    _pyplugin.register(NoCounts)
    _pyplugin.register(ReplaceNoCounts)
    for ident, cmd in (("nc1", "nocounts run"), ("nc2", "replnc run")):
        spill = tmp_path / "out.txt"
        spill.write_text("hi\n", encoding="utf-8")
        row = {"id": ident, "cmd": cmd, "status": "ok", "exit": 0,
               "stdout": {"path": str(spill)}, "attrs": {}}
        out = process(row, {})
        assert out["processing"].get("verdict") == "ok"
        assert "counts" not in out["processing"]


def test_engine_failed_row_carries_counts_and_sidecar(tmp_path):
    from pathlib import Path
    spill = tmp_path / "out.txt"
    err = tmp_path / "err.txt"
    text = "".join(f"____ test_f{i} ____\nE       assert {i} == 999\n" for i in range(30))
    text += "= 30 failed in 1s =\n"
    spill.write_text(text, encoding="utf-8")
    err.write_text("error: boom\n", encoding="utf-8")
    row = {"id": "p1", "cmd": "pytest -q", "status": "error", "exit": 1,
           "stdout": {"path": str(spill)}, "stderr": {"path": str(err)}, "attrs": {}}
    out = process(row, {})
    assert out["processing"].get("verdict") == "failed"
    assert out["processing"].get("counts", {}).get("failed") == 30
    assert "error: boom" in Path(out["errors"]["file"]).read_text(encoding="utf-8")

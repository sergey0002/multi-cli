"""P0-аудит (doc/museaudit.md): конфиг answer/where, tokens, inline, dedup verdict.

Покрывает код-фиксы F2–F4/F7/F8 и правки конституции M1–M13.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from multi_cli import exec as exec_mod
from multi_cli import rowview, tokens
from multi_cli.plugins import _answers
from multi_cli.plugins._doc import OutputDoc, estimate_tokens


def _doc(text: str = "x", raw: str | None = None) -> OutputDoc:
    body = text if raw is None else raw
    return OutputDoc(text=text, raw_text=body, stderr_text="",
                     status="ok", exit_code=0,
                     settings={"stdout_path": "/spill/out",
                               "stderr_path": "/spill/err"})


def run_json(capsys, argv):
    code = exec_mod.main(argv)
    out = capsys.readouterr().out
    rows, meta = [], {}
    for line in out.splitlines():
        obj = json.loads(line)
        if "_meta" in obj:
            meta = obj["_meta"]
        else:
            rows.append(obj)
    return code, rows, meta


def test_where_threshold_from_settings():
    doc = _doc("x" * 50)
    doc.settings["answer_where_max_bytes"] = 10
    assert _answers._where(doc, errors=True) == {
        "full": "/spill/out", "errors": "/spill/err"}
    doc.settings["answer_where_max_bytes"] = 1000
    assert _answers._where(doc, errors=True) is None


def test_finish_items_cap_from_settings():
    doc = _doc("x" * 50)
    doc.settings["answer_max_items"] = 2
    _answers._finish(doc, "ok", {"n": 3}, ["a", "b", "c"])
    assert doc.where_refs == {"full": "/spill/out"}
    assert doc.items == ["a", "b", "c"]


def test_render_answer_where_not_truncated():
    doc = _doc()
    long_path = "/tmp/" + "d" * 260 + "/stdout"
    doc.answer("ok", {"files": 1}, ["a"], {"full": long_path})
    rendered = doc.render_answer()
    assert f"where: full={long_path}" in rendered
    assert "…[cut]" not in rendered


def test_estimate_tokens_uses_unified_counter():
    text = "alpha beta gamma delta " * 5
    assert estimate_tokens(text) == tokens.count(text)


def test_inline_text_skips_oversized_file_without_reading(tmp_path):
    big = tmp_path / "big.txt"
    big.write_text("x" * 1000, encoding="utf-8")
    assert rowview._inline_text(str(big), 10) is None
    small = tmp_path / "small.txt"
    small.write_text("ok", encoding="utf-8")
    assert rowview._inline_text(str(small), 10) == "ok"
    assert rowview._inline_text(str(tmp_path / "missing"), 10) is None
    # stat прошёл, а чтение упало (директория) — None, без исключения.
    assert rowview._inline_text(str(tmp_path), 10**9) is None


def test_fail_open_without_channels_keeps_state():
    from multi_cli.plugins import _engine
    row = {"id": "fo1", "processing": {"plugin": "generic", "applied": []}}
    out = _engine._fail_open(row, {}, row["processing"], RuntimeError("x"), "", "")
    assert out["processing"]["state"] == "failed_fail_open"
    assert "fail_open" in out["processing"]["applied"]


def test_pytest_pipeline_refusal_and_hint():
    from multi_cli import store
    from multi_cli.plugins import process
    ident = "pp1"
    row = {"id": ident, "cmd": "pytest -q | tail -2", "status": "ok",
           "exit": 0, "stdout": store.spill(ident, "stdout", "....\n"),
           "stderr": store.spill(ident, "stderr", ""), "attrs": {}}
    out = process(row, {})
    assert out["processing"]["state"] == "skipped_no_answer"
    assert "view" not in out
    assert "answer unavailable" in out.get("hint", "")
    assert "pipeline:" in out.get("hint", "")


def test_hints_args_are_ascii_english():
    from multi_cli import hints
    text = hints.format_args("exec")
    assert text and text.isascii()
    assert "run ID only if all DEP status=ok" in text


def test_dedup_row_preserves_verdict_and_counts(capsys, tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "new.txt").write_text("x", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code1, rows1, _ = run_json(capsys, [
        "--cmd", "id=st1 :: git status"])
    code2, rows2, _ = run_json(capsys, [
        "--cmd", "id=st2 :: git status"])
    assert code1 == code2 == 0
    first, second = rows1[0], rows2[0]
    assert second["stdout"]["dup_of"] == "st1"
    assert second["processing"]["state"] == "skipped_duplicate"
    assert first["processing"]["verdict"] == "ok"
    assert second["processing"]["verdict"] == first["processing"]["verdict"]
    assert second["processing"]["counts"] == first["processing"]["counts"]

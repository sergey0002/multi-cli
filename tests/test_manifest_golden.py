"""D1 — byte-for-byte golden: поведение плагинов не меняется при конвертации.

Источник golden — ``tests/golden/manifests/*.json``; обновляется только
``scripts/gen_plugin_golden.py --update`` после явного решения (план 22 D6),
``--check`` — сверка в CI. После конвертации плагинов в Python-классы этот тест
обязан остаться зелёным без правки golden.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "golden" / "manifests"


def _run(monkeypatch, manifest: str, argv: list[str], ident: str,
         text: str, err: str = "", code: int = 0):
    tmp = tempfile.mkdtemp(prefix="mc-golden-test-")
    monkeypatch.setenv("MULTI_CLI_RESULTS", tmp)
    monkeypatch.delenv("MULTI_CLI_CONFIG", raising=False)
    from multi_cli import store
    from multi_cli.plugins import process

    row = {
        "id": ident, "cmd": " ".join(argv),
        "status": "ok" if code == 0 else "error", "exit": code,
        "stdout": store.spill(ident, "stdout", text),
        "stderr": store.spill(ident, "stderr", err),
        "attrs": {},
    }
    out = process(row, {})
    view = ""
    if out.get("view"):
        view = Path(out["view"]["path"]).read_text(encoding="utf-8")
    # golden хранит нормализованные пути: temp-корень заменяется плейсхолдером,
    # дата spill-каталога — тоже (иначе golden ломается при смене дня).
    def _norm(s: str) -> str:
        return re.sub(r"/\d{4}-\d{2}-\d{2}/", "/<date>/",
                      s.replace(tmp, "<spill>").replace(ident, "<id>"))

    view = _norm(view)
    out["hint"] = _norm(out.get("hint", ""))
    return out, view


@pytest.mark.parametrize("path", sorted(GOLDEN.glob("*.json")),
                         ids=lambda p: p.stem)
def test_manifest_golden(path, monkeypatch):
    data = json.loads(path.read_text(encoding="utf-8"))
    for index, case in enumerate(data["cases"]):
        # Кейс может переопределять argv (другой флаг sed/grep/ls).
        out, view = _run(monkeypatch, data["manifest"],
                         case.get("argv") or data["argv"],
                         f"gt-{data['manifest'].replace('/', '-')}-{index}",
                         case["input"], case.get("stderr", ""),
                         int(case.get("exit", 0) or 0))
        assert view == case["view"], f"{data['manifest']}/{case['name']}: view"
        # applied-маркеры внутренние: при конвертации YAML → Python они
        # меняются ('line_ops' → 'plugin:<name>'); пользовательский результат
        # (view, state, hint) обязан совпадать байт-в-байт.
        assert out["processing"].get("state") == case["state"], (
            f"{data['manifest']}/{case['name']}: state")
        assert out.get("hint", "") == case["hint"], (
            f"{data['manifest']}/{case['name']}: hint")
        expected = case.get("expect_answer")
        if expected is not None:
            assert (out.get("view") or {}).get("format") == "answer", (
                f"{data['manifest']}/{case['name']}: view.format=answer")
            assert view == expected, (
                f"{data['manifest']}/{case['name']}: expect_answer")
        expected_verdict = case.get("expect_verdict")
        if expected_verdict is not None:
            assert (out.get("processing") or {}).get("verdict") == expected_verdict, (
                f"{data['manifest']}/{case['name']}: expect_verdict")


def test_golden_covers_all_manifests():
    """Golden покрывает все встроенные плагины (бывшие манифесты)."""
    from multi_cli.plugins import _pyplugin

    _pyplugin._ensure_loaded()
    names = {getattr(cls, "name", "") for cls in _pyplugin.PLUGINS.values()}
    have = {json.loads(p.read_text(encoding="utf-8"))["manifest"]
            for p in GOLDEN.glob("*.json")}
    # git/_parent — бывший общий родитель, отдельного плагина не имеет.
    assert have - {"git/_parent"} == names

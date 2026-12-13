#!/usr/bin/env python3
"""gen_plugin_golden.py — обновление/проверка byte-for-byte golden плагинов.

Golden-файлы ``tests/golden/manifests/*.json`` — источник истины для view,
state и hint. Этот скрипт повторяет прогон ``tests/test_manifest_golden.py``:

* ``--check``  — сравнить текущий вывод с golden, rc 1 при расхождении (CI);
* ``--update`` — перезаписать ожидаемые значения после явного решения.

Входные данные кейса (``input``, ``stderr``, ``exit``, ``argv``) не меняются.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GOLDEN = ROOT / "tests" / "golden" / "manifests"


_GEN_ROOT = tempfile.mkdtemp(prefix="mc-golden-gen-")


def _norm(text: str) -> str:
    """Заменить корень spill на плейсхолдер: golden не зависит от temp-пути и даты."""
    return re.sub(r"/\d{4}-\d{2}-\d{2}/", "/<date>/",
                  text.replace(_GEN_ROOT, "<spill>"))


def _run(argv, ident, text, err="", code=0):
    tmp = _GEN_ROOT
    os.environ["MULTI_CLI_RESULTS"] = tmp
    os.environ.pop("MULTI_CLI_CONFIG", None)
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
        view = _norm(Path(out["view"]["path"]).read_text(encoding="utf-8"))
    out["hint"] = _norm(out.get("hint", "")).replace(ident, "<id>")
    return out, view.replace(ident, "<id>")


def _compute(data):
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    cls = _pyplugin.PLUGINS.get(data["manifest"])
    answers = getattr(cls, "answers", None) if cls else None
    cases = []
    for index, case in enumerate(data["cases"]):
        # Кейс может переопределять argv (например, другой флаг sed/grep).
        argv = case.get("argv") or data["argv"]
        out, view = _run(argv, f"gen-{data['manifest'].replace('/', '-')}-{index}",
                         case["input"], case.get("stderr", ""),
                         int(case.get("exit", 0) or 0))
        fmt = (out.get("view") or {}).get("format")
        cases.append({
            **case,
            "view": view,
            "has_view": bool(out.get("view")),
            "applied": (out.get("processing") or {}).get("applied", []),
            "state": (out.get("processing") or {}).get("state"),
            "hint": out.get("hint", ""),
            "answers": answers,
            "expect_answer": view if fmt == "answer" else None,
            "expect_verdict": (out.get("processing") or {}).get("verdict"),
        })
    return {**data, "cases": cases}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--update", action="store_true")
    args = parser.parse_args(argv)

    failures = []
    for path in sorted(GOLDEN.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        updated = _compute(data)
        old = {c["name"]: c for c in data["cases"]}
        for case in updated["cases"]:
            before = old[case["name"]]
            for key in ("view", "state", "hint", "expect_answer", "expect_verdict"):
                if before.get(key) != case.get(key):
                    failures.append(f"{path.name}:{case['name']}: {key}")
        if args.update:
            path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    if args.update:
        print(f"golden: updated ({len(failures)} changed fields)")
        return 0
    if failures:
        print("golden mismatch:\n" + "\n".join(failures[:50]))
        return 1
    print("golden: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

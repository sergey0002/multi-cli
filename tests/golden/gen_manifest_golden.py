#!/usr/bin/env python3
"""Генератор byte-for-byte golden для YAML-манифестов (план 21 D1).

Для каждого манифеста прогоняет его ``tests:`` кейсы через движок и сохраняет
итоговый view, ``processing`` и hint. Golden фиксирует текущее поведение ДО
конвертации в Python-классы; после конвертации ``tests/test_manifest_golden.py``
обязан дать байт-в-байт те же результаты.

Запуск: .venv/bin/python tests/golden/gen_manifest_golden.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "tests" / "golden" / "manifests"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="mc-golden-")
    os.environ["MULTI_CLI_RESULTS"] = tmp
    os.environ.pop("MULTI_CLI_CONFIG", None)
    from multi_cli import store
    from multi_cli.plugins import _manifest, process

    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for manifest in _manifest.load_manifests():
        name = manifest["name"]
        argv = (manifest.get("match") or {}).get("argv_prefix") or []
        cases = []
        for index, case in enumerate(manifest.get("tests") or []):
            text = str(case.get("input", ""))
            err = str(case.get("stderr", ""))
            code = int(case.get("exit", 0) or 0)
            ident = f"golden-{name.replace('/', '-')}-{index}"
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
            cases.append({
                "name": case.get("name", f"case-{index}"),
                "input": text,
                "stderr": err,
                "exit": code,
                "view": view,
                "has_view": bool(out.get("view")),
                "applied": out["processing"].get("applied", []),
                "state": out["processing"].get("state", ""),
                "hint": out.get("hint", ""),
            })
            total += 1
        payload = {"manifest": name, "argv": list(argv), "cases": cases}
        path = OUT / (name.replace("/", "__") + ".json")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        print(f"{name}: {len(cases)} case(s) -> {path.relative_to(ROOT)}")
    print(f"total cases: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

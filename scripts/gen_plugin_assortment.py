#!/usr/bin/env python3
"""gen_plugin_assortment.py — синхронизация реестра ассортимента с кодом.

Builtin-записи пересобираются из живых Python-классов (`caption`,
`argv_prefix`, производные `attrs`) и golden-манифестов (`tests/golden/
manifests/*.json`): `golden` — число кейсов, `saving_pct` — экономия байтов по
всему корпусу кейсов `(1 - view / (input+stderr)) * 100` (включая пустые и
edge-кейсы, поэтому у маленьких входов возможна отрицательная величина).

Кандидаты `tier-a`/`tier-b` сохраняются из текущего реестра, кроме уже
реализованных (переходят в `builtin`) и отклонённых (`REJECTED`: generic
python-плагин запрещён `references/hints-playbook.md`).

Использование: `--check` (rc 1 при расхождении) / `--update`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REGISTRY = ROOT / "research" / "plugin-assortment.json"
GOLDEN = ROOT / "tests" / "golden" / "manifests"
SCHEMA = 1
GENERATED = "2026-12-15"
REJECTED = {"script/python"}


def _golden_stats() -> dict[str, tuple[int, float]]:
    """{plugin: (golden_cases, saving_pct)} по golden-манифестам."""
    stats: dict[str, tuple[int, float]] = {}
    for path in sorted(GOLDEN.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        raw_total = view_total = 0
        cases = data.get("cases") or []
        for case in cases:
            raw_total += len(str(case.get("input") or "").encode("utf-8"))
            raw_total += len(str(case.get("stderr") or "").encode("utf-8"))
            view_total += len(str(case.get("view") or "").encode("utf-8"))
        pct = round((1.0 - view_total / raw_total) * 100.0, 1) if raw_total else 0.0
        stats[data["manifest"]] = (len(cases), pct)
    return stats


def build_registry(old: dict) -> dict:
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    vocabulary = list(old.get("attrs_vocabulary") or [])
    golden = _golden_stats()
    builtin_ids = {cls.name for cls in _pyplugin.PLUGINS.values()}
    builtins = []
    for cls in sorted(_pyplugin.PLUGINS.values(), key=lambda c: c.name):
        name = cls.name
        domain = name.split("/", 1)[0]
        attrs = sorted(
            key for key in vocabulary
            if getattr(cls, key, None) not in (None, False, "", [], {}, ()))
        cases, pct = golden.get(name, (0, 0.0))
        caption = (getattr(cls, "caption", "") or f"{name} digest").strip()
        builtins.append({
            "id": name,
            "family": domain,
            "argv_prefix": list(getattr(cls, "argv_prefix", ()) or ()),
            "status": "builtin",
            "caption": caption,
            "attrs": attrs,
            "evidence": {
                "ratchet": {"golden": cases, "saving_pct": pct},
                "source": f"multi_cli/plugins/{domain}/{name.rsplit('/', 1)[-1]}/plugin.py",
            },
        })
    candidates = [
        item for item in (old.get("plugins") or [])
        if item.get("status") != "builtin"
        and item.get("id") not in builtin_ids
        and item.get("id") not in REJECTED
    ]
    return {
        "schema": SCHEMA,
        "generated": GENERATED,
        "note": ("Assortment registry: builtin Python plugins (derived from plugin "
                 "classes + golden corpus bytes; saving_pct includes edge cases) "
                 "and Tier A/B candidates. Regenerate: scripts/gen_plugin_assortment.py --update."),
        "sources": [
            "multi_cli/plugins/<domain>/<name>/plugin.py",
            "tests/golden/manifests/*.json",
            "research/06-plugin-candidates.md",
        ],
        "attrs_vocabulary": vocabulary,
        "plugins": builtins + candidates,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--update", action="store_true")
    args = parser.parse_args(argv)
    old = json.loads(REGISTRY.read_text(encoding="utf-8"))
    new = build_registry(old)
    if args.update:
        REGISTRY.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        builtin = sum(1 for p in new["plugins"] if p["status"] == "builtin")
        print(f"assortment: updated ({builtin} builtin, {len(new['plugins'])} total)")
        return 0
    if old != new:
        print("assortment: registry is stale; run scripts/gen_plugin_assortment.py --update")
        return 1
    print("assortment: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""verify_manifests.py — отчёт по манифестам плагинов (план 20, P0).

Показывает по каждому *.yml: загружен ли, имя плагина, ошибки валидации
(неизвестные ключи, отсутствие name/match.argv_prefix, битый YAML).

Запуск:
  python scripts/verify_manifests.py            # отчёт, exit 1 при ошибках
  python scripts/verify_manifests.py --quiet    # только итог
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from multi_cli.plugins import _manifest, manifest_errors, reset_cache  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Отчёт по манифестам плагинов")
    ap.add_argument("--quiet", action="store_true", help="только итоговая строка")
    args = ap.parse_args()

    reset_cache()
    loaded = _manifest.load_manifests(force=True)
    errors = manifest_errors()

    by_source = {str(m.get("_source", "")): m["name"] for m in loaded}
    error_by_source: dict[str, list[str]] = {}
    for err in errors:
        path = err.split(":", 1)[0]
        error_by_source.setdefault(path, []).append(err)

    rows: list[tuple[str, str, str]] = []
    for d in _manifest._candidate_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.yml")):
            src = str(f)
            name = by_source.get(src)
            if name:
                status = "ok"
            else:
                status = "SKIP"
            rows.append((f.name, name or "-", status))

    ok = sum(1 for _, _, st in rows if st == "ok")
    skipped = len(rows) - ok
    if not args.quiet:
        print(f"{'файл':40} {'плагин':30} статус")
        for fname, name, status in rows:
            print(f"{fname:40} {name:30} {status}")
        for src, errs in sorted(error_by_source.items()):
            for err in errs:
                print(f"ERROR {err}")
    print(f"итог: файлов={len(rows)} ok={ok} skip={skipped} ошибок={len(errors)}")
    return 1 if (errors or skipped) else 0


if __name__ == "__main__":
    raise SystemExit(main())

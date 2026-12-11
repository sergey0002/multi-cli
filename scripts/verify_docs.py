#!/usr/bin/env python3
"""verify_docs.py — сверка документации с кодом (план 21 D3).

Проверяет:

1. каждый ключ ``DEFAULT_CONFIG`` описан в ``doc/state/02-cli-config.md``
   (таблица 2.2) и наоборот — в таблице нет выдуманных ключей;
2. в документации и коде пакета не осталось YAML-файлов/веток (C3):
   ``multi_cli/hints.yml``, ``*/manifests/*.yml`` отсутствуют;
3. актуальные документы (README и ``doc/state``) не ссылаются на удалённые
   модули (``_lineops``, ``_state``, ``_manifest``, ``builtin_snapshot``);
   исторические планы и журнал редакций вправе описывать демонтаж.

Выход: ``0`` — ошибок нет; ``1`` — напечатан список расхождений.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from multi_cli import config  # noqa: E402

DOC = ROOT / "doc" / "state" / "02-cli-config.md"
REMOVED = ("_lineops", "_state.py", "_manifest", "builtin_snapshot",
           "generate_builtin_snapshot", "verify_manifests")


def config_key_problems() -> list[str]:
    text = DOC.read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `([a-z_]+)` \|", text, re.M))
    actual = set(config.DEFAULT_CONFIG)
    problems = []
    for key in sorted(actual - documented):
        problems.append(f"02-cli-config.md: ключ {key!r} не описан")
    for key in sorted(documented - actual):
        problems.append(f"02-cli-config.md: ключ {key!r} отсутствует в DEFAULT_CONFIG")
    # план 19: устаревшие ключи обязаны быть помечены в документации.
    for old_key, new_key in config.DEPRECATED_TOKEN_KEYS.items():
        row = next((line for line in text.splitlines()
                    if line.startswith(f"| `{old_key}` |")), "")
        if "deprecated" not in row and "устарел" not in row.lower():
            problems.append(f"02-cli-config.md: {old_key!r} не помечен как устаревший")
        if new_key not in actual:
            problems.append(f"DEFAULT_CONFIG: нет токеновой замены {new_key!r}")
    return problems


def yaml_problems() -> list[str]:
    problems = []
    for pattern in ("multi_cli/**/*.yml", "multi_cli/**/*.yaml"):
        for path in ROOT.glob(pattern):
            problems.append(f"C3: YAML-файл в пакете: {path.relative_to(ROOT)}")
    for path in ROOT.glob("multi_cli/**/manifests/*.yml"):
        problems.append(f"C3: YAML-манифест: {path.relative_to(ROOT)}")
    return problems


# Исторические документы (планы, CHANGELOG, журнал редакций конституции)
# вправе упоминать удалённые модули — они описывают демонтаж.
HISTORICAL_MARKER = ("удалён", "удален", "removed", "demolished",
                     "dismantled", "больше не")


def stale_reference_problems() -> list[str]:
    problems = []
    docs = [ROOT / "README.md",
            *sorted((ROOT / "doc" / "state").glob("*.md"))]
    for path in docs:
        if not path.is_file():
            continue
        for number, line in enumerate(
                path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if any(marker in line.lower() for marker in HISTORICAL_MARKER):
                continue
            for name in REMOVED:
                # `_manifest` в `test_manifest_golden.py` — имя теста, а не
                # ссылка на удалённый модуль; требуем границы идентификатора.
                pattern = (rf"(?<![A-Za-z0-9_]){re.escape(name)}"
                           rf"(?![A-Za-z0-9_])" if name.startswith("_")
                           else re.escape(name))
                if re.search(pattern, line):
                    problems.append(
                        f"{path.relative_to(ROOT)}:{number}: ссылка на удалённое {name!r}")
    return problems


def main() -> int:
    problems = config_key_problems() + yaml_problems() + stale_reference_problems()
    for line in problems:
        print(line)
    if not problems:
        print(f"verify_docs: ok ({len(config.DEFAULT_CONFIG)} ключей, YAML отсутствует)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""verify_docs.py — сверка документации с кодом (план 21 D3).

Проверяет:

1. каждый ключ ``DEFAULT_CONFIG`` описан в ``doc/state/02-cli-config.md``
   (таблица 2.2) и наоборот — в таблице нет выдуманных ключей;
2. в документации и коде пакета не осталось YAML-файлов/веток (C3):
   ``multi_cli/hints.yml``, ``*/manifests/*.yml`` отсутствуют;
3. актуальные документы (README и ``doc/state``) не ссылаются на удалённые
   модули (``_lineops``, ``_state``, ``_manifest``, ``builtin_snapshot``);
   исторические планы и журнал редакций вправе описывать демонтаж;
4. ``references/`` синхронизированы с кодом: все ключи ``DEFAULT_CONFIG``
   описаны в ``references/config.md``, каталог плагинов в
   ``references/plugins.md`` совпадает с реестром, ключевые факты на месте;
5. копия навыка ``.kilo/skills/multi-cli/`` (SKILL.md + ``references/*.md``)
   побайтно совпадает с корневыми ``SKILL.md``/``references/``.
   ``--sync`` обновляет копию перед проверкой.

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
REFERENCES = ROOT / "references"
SKILL_SRC = ROOT / "SKILL.md"
KILO_SKILL = ROOT / ".kilo" / "skills" / "multi-cli"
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


def subkey_problems() -> list[str]:
    text = DOC.read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `([a-z_]+(?:\.[a-z_]+)+)` \|", text, re.M))
    actual = {f"{k}.{sk}" for k, v in config.DEFAULT_CONFIG.items()
              if isinstance(v, dict) for sk in v}
    from multi_cli import rowview
    actual |= {f"row.{k}" for k in rowview.DEFAULT_ROW}
    problems = [f"02-cli-config.md: под-ключ {key!r} не описан"
                for key in sorted(actual - documented)]
    problems += [f"02-cli-config.md: под-ключ {key!r} отсутствует в DEFAULT_CONFIG/rowview"
                 for key in sorted(documented - actual)]
    return problems


def version_problems() -> list[str]:
    from multi_cli import __version__
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    found = match.group(1) if match else None
    if found != __version__:
        return [f"версия расходится: pyproject={found!r} __init__={__version__!r}"]
    return []


def enum_problems() -> list[str]:
    text = (ROOT / "doc" / "constitution.md").read_text(encoding="utf-8")
    tokens = ("ok", "error", "timeout", "skipped",
              "applied", "skipped_not_smaller", "skipped_no_answer",
              "passthrough_inline", "skipped_protected", "skipped_duplicate",
              "skipped_mtime", "skipped_nul_stdout", "binary_metadata",
              "raw_bypass", "failed_fail_open", "skipped_requirement",
              "empty_error", "original_only",
              "lines", "json", "tree", "answer")
    return [f"constitution.md: нет перечисления {tok!r}" for tok in tokens
            if f"`{tok}`" not in text]


def hints_key_problems() -> list[str]:
    import json as _json
    hints = _json.loads((ROOT / "multi_cli" / "hints.json").read_text(encoding="utf-8"))
    flat: set[str] = set()

    def walk(prefix: str, node) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(f"{prefix}.{k}" if prefix else k, v)
        else:
            flat.add(prefix)

    walk("", hints)
    doc = DOC.read_text(encoding="utf-8")
    return [f"02-cli-config.md: ключ hints.json {key!r} не описан"
            for key in sorted(flat) if f"`{key}`" not in doc]


def _skill_pairs() -> list[tuple[Path, Path]]:
    pairs = [(SKILL_SRC, KILO_SKILL / "SKILL.md")]
    if REFERENCES.is_dir():
        for path in sorted(REFERENCES.glob("*.md")):
            pairs.append((path, KILO_SKILL / "references" / path.name))
    return pairs


def sync_skill_copy() -> None:
    """Скопировать SKILL.md и references/*.md в .kilo-копию навыка."""
    for src, dst in _skill_pairs():
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())


def references_problems() -> list[str]:
    problems: list[str] = []
    cfg = REFERENCES / "config.md"
    if not cfg.is_file():
        return ["references/config.md отсутствует"]
    text = cfg.read_text(encoding="utf-8")
    for key in sorted(config.DEFAULT_CONFIG):
        if not re.search(rf"`{re.escape(key)}(?:\.|`)", text):
            problems.append(f"references/config.md: ключ {key!r} не описан")
    facts = (
        ("config.md", ("tiktoken", "multi-metrics")),
        ("output.md", ("original_only", "answer.max_items")),
        ("plugins.md", ("answers", "original_only")),
    )
    for name, needles in facts:
        path = REFERENCES / name
        body = path.read_text(encoding="utf-8") if path.is_file() else ""
        for needle in needles:
            if needle not in body:
                problems.append(f"references/{name}: нет факта {needle!r}")
    return problems


def references_catalog_problems() -> list[str]:
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    actual = {cls.name for cls in _pyplugin.PLUGINS.values()}
    path = REFERENCES / "plugins.md"
    if not path.is_file():
        return ["references/plugins.md отсутствует"]
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    listed: set[str] = set()
    for domain, count, cells in re.findall(
            r"^\|\s*`([a-z0-9_-]+)`\s*\|\s*(\d+)\s*\|\s*(.*?)\s*\|\s*$",
            text, re.M):
        names = [n for n in re.findall(r"`([^`]+)`", cells) if n]
        if len(names) != int(count):
            problems.append(
                f"references/plugins.md: домен {domain!r}: заявлено {count}, "
                f"перечислено {len(names)}")
        listed.update(name if name in actual else f"{domain}/{name}"
                      for name in names)
    for name in sorted(actual - listed):
        problems.append(f"references/plugins.md: нет плагина {name!r}")
    for name in sorted(listed - actual):
        problems.append(f"references/plugins.md: лишний плагин {name!r}")
    m = re.search(r"Каталог плагинов \((\d+) класса?\)", text)
    if m and int(m.group(1)) != len(actual):
        problems.append(
            f"references/plugins.md: в заголовке {m.group(1)} классов, "
            f"в реестре {len(actual)}")
    return problems


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def skill_copy_problems() -> list[str]:
    problems: list[str] = []
    for src, dst in _skill_pairs():
        if not dst.is_file():
            problems.append(
                f".kilo-копия: нет {_display(dst)} "
                f"(запусти scripts/verify_docs.py --sync)")
        elif src.read_bytes() != dst.read_bytes():
            problems.append(
                f".kilo-копия расходится: {_display(dst)} "
                f"(запусти scripts/verify_docs.py --sync)")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--sync" in args:
        sync_skill_copy()
        print("verify_docs: skill copy synced")
    problems = (config_key_problems() + yaml_problems() + stale_reference_problems()
                + subkey_problems() + version_problems() + enum_problems()
                + hints_key_problems() + references_problems()
                + references_catalog_problems() + skill_copy_problems())
    for line in problems:
        print(line)
    if not problems:
        print(f"verify_docs: ok ({len(config.DEFAULT_CONFIG)} ключей, YAML отсутствует)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

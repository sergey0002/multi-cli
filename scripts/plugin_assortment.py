#!/usr/bin/env python3
"""plugin_assortment.py — выбор ассортимента плагинов без истории Kilo (план 21 E2).

Читает реестр ``research/plugin-assortment.json`` (E1) и ранжирует кандидатов по
детерминированной формуле:

    priority = 100 * (0.45*impact + 0.30*volume + 0.15*spread
                      - 0.05*risk - 0.05*size)

где каждый фактор нормирован в ``0..1``:

* ``impact``  — ожидаемая экономия токенов (ratchet-фикстура или оценка исследования);
* ``volume``  — частотный сигнал: доля задач бенчмарка в семействе + tier-признак
  (Tier A = 1.0, Tier B = 0.7, builtin без замера = 0.4);
* ``spread``  — широта покрытия: число атрибутов/механизмов, которые кандидат
  разделяет с другими (чем больше, тем полезнее общий механизм);
* ``risk``    — риск потери фактов (1.0 для content-триггеров и diff-подобных,
  0.3 для counts-first, 0.15 для progress-only, 0.5 по умолчанию);
* ``size``    — стоимость реализации (1.0 = новый механизм, 0.5 = новый класс
  на существующем механизме, 0.2 = синоним существующего).

Атрибуты: жадный set-cover по массе приоритета — минимальный набор атрибутов,
покрывающий ``>= coverage`` (по умолчанию 95%) суммарного приоритета.

Без Kilo рейтинг помечается ``confidence = low|medium|high``:
``high`` — есть ratchet-замер, ``medium`` — Tier A/B с оценкой из исследования,
``low`` — только совпадение по семейству.

Выход: Markdown (по умолчанию) или ``--json``. Код возврата 0.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "research" / "plugin-assortment.json"
BENCH = ROOT / "benchmark" / "15-benchmark-report.json"

#: Версия схемы реестра и отчёта (F2). Старые отчёты без версии считаются 1.
SCHEMA_VERSION = 1
REQUIRED_ENTRY_FIELDS = ("id", "family", "argv_prefix", "status", "caption",
                         "attrs", "evidence")

WEIGHTS = {"impact": 0.45, "volume": 0.30, "spread": 0.15,
           "risk": 0.05, "size": 0.05}
TIER_VOLUME = {"tier-a": 1.0, "tier-b": 0.7}
RISK_BY_KIND = {"counts": 0.3, "progress": 0.15, "content": 1.0, "diff": 0.9}
DEFAULT_RISK = 0.5


def _family_volume() -> dict[str, float]:
    """Доля задач бенчмарка по семейству (0..1), нормированная на максимум."""
    if not BENCH.is_file():
        return {}
    report = json.loads(BENCH.read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    for result in report.get("results", []):
        family = str(result.get("id", "")).split("-")[0]
        counts[family] = counts.get(family, 0) + 1
    top = max(counts.values()) if counts else 0
    if not top:
        return {}
    return {family: round(value / top, 3) for family, value in counts.items()}


def validate_registry(data: dict) -> list[dict]:
    """Проверить реестр по схеме (F2); вернуть список записей или бросить ValueError."""
    version = data.get("schema_version")
    if version not in (None, SCHEMA_VERSION):
        raise ValueError(f"неподдерживаемая версия схемы реестра: {version}")
    entries = data.get("plugins")
    if not isinstance(entries, list) or not entries:
        raise ValueError("реестр не содержит plugins")
    seen = set()
    for entry in entries:
        missing = [field for field in REQUIRED_ENTRY_FIELDS if field not in entry]
        if missing:
            raise ValueError(f"запись {entry.get('id', '?')}: нет полей {missing}")
        if entry["id"] in seen:
            raise ValueError(f"дубликат id: {entry['id']}")
        seen.add(entry["id"])
        if entry["status"] not in {"builtin", "tier-a", "tier-b"}:
            raise ValueError(f"{entry['id']}: неизвестный status {entry['status']!r}")
    return entries


def load_kilo(path: str | Path) -> dict[str, float]:
    """Доли токенов по семействам из отчёта kilo_history_stats (F2/E5)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    version = data.get("schema_version")
    if version not in (None, SCHEMA_VERSION):
        raise ValueError(f"неподдерживаемая версия схемы Kilo-отчёта: {version}")
    families = data.get("families") or []
    total = sum(int(row.get("tokens", 0)) for row in families) or 1
    return {str(row.get("family")): round(int(row.get("tokens", 0)) / total, 4)
            for row in families if row.get("tokens")}


def _impact(entry: dict) -> float:
    evidence = entry.get("evidence") or {}
    if evidence.get("impact") is not None:
        return float(evidence["impact"])
    ratchet = evidence.get("ratchet") or {}
    saving = ratchet.get("saving_pct")
    if saving is None:
        return 0.0
    return max(0.0, min(1.0, float(saving) / 100.0))


def _volume(entry: dict, family_volume: dict[str, float]) -> float:
    if entry.get("status") in TIER_VOLUME:
        return TIER_VOLUME[entry["status"]]
    return family_volume.get(entry.get("family", ""), 0.4)


def _spread(entry: dict) -> float:
    return min(1.0, len(entry.get("attrs") or []) / 4.0)


def _risk(entry: dict) -> float:
    kind = (entry.get("evidence") or {}).get("kind")
    if kind in RISK_BY_KIND:
        return RISK_BY_KIND[kind]
    return DEFAULT_RISK


def _size(entry: dict) -> float:
    evidence = entry.get("evidence") or {}
    if evidence.get("size") is not None:
        return float(evidence["size"])
    return 0.5 if entry.get("status") != "builtin" else 0.2


def _confidence(entry: dict) -> str:
    evidence = entry.get("evidence") or {}
    if evidence.get("ratchet", {}).get("saving_pct") is not None:
        return "high"
    if evidence.get("impact") is not None or entry.get("status") in TIER_VOLUME:
        return "medium"
    return "low"


def score(entries: list[dict], family_volume: dict[str, float] | None = None) -> list[dict]:
    """Вернуть отсортированный рейтинг с факторами и итоговым приоритетом."""
    family_volume = family_volume if family_volume is not None else _family_volume()
    rated = []
    for entry in entries:
        factors = {
            "impact": round(_impact(entry), 3),
            "volume": round(_volume(entry, family_volume), 3),
            "spread": round(_spread(entry), 3),
            "risk": round(_risk(entry), 3),
            "size": round(_size(entry), 3),
        }
        priority = (WEIGHTS["impact"] * factors["impact"]
                    + WEIGHTS["volume"] * factors["volume"]
                    + WEIGHTS["spread"] * factors["spread"]
                    - WEIGHTS["risk"] * factors["risk"]
                    - WEIGHTS["size"] * factors["size"])
        rated.append({**entry, "factors": factors,
                      "priority": round(100 * max(0.0, min(1.0, priority)), 1),
                      "confidence": _confidence(entry)})
    rated.sort(key=lambda item: (-item["priority"], item["id"]))
    return rated


def select_attrs(rated: list[dict], coverage: float = 0.95) -> list[dict]:
    """Жадный set-cover: минимальный набор атрибутов с покрытием >= coverage."""
    # Знаменатель — только масса кандидатов с атрибутами: остальные не могут
    # быть покрыты ни одним атрибутом по определению.
    total = sum(item["priority"] for item in rated if item["attrs"]) or 1.0
    remaining = {item["id"]: item for item in rated if item["attrs"]}
    picked: list[dict] = []
    covered = 0.0
    while remaining:
        best_name, best_mass, best_ids = None, 0.0, []
        for name in {a for item in remaining.values() for a in item["attrs"]}:
            mass = sum(item["priority"] for item in remaining.values()
                       if name in item["attrs"])
            if mass > best_mass or (mass == best_mass and name < (best_name or name)):
                best_name, best_mass = name, mass
                best_ids = [key for key, item in remaining.items()
                            if name in item["attrs"]]
        if best_name is None or best_mass <= 0:
            break
        picked.append({"attr": best_name, "covers": sorted(best_ids),
                       "mass": round(best_mass, 1)})
        for key in best_ids:
            remaining.pop(key, None)
        covered += best_mass
        if covered / total >= coverage:
            break
    return picked


def render_markdown(rated: list[dict], attrs: list[dict], coverage: float) -> str:
    lines = [
        "# Ассортимент плагинов v0 (без истории Kilo)",
        "",
        "Рейтинг детерминирован: `priority = 100 * (0.45*impact + 0.30*volume "
        "+ 0.15*spread - 0.05*risk - 0.05*size)`.",
        f"Атрибуты: жадный set-cover до {int(coverage * 100)}% массы приоритета.",
        "",
        "## 1. Кандидаты",
        "",
        "| # | Плагин | Статус | Приоритет | Уверенность | impact | volume | spread |"
        " risk | size | Атрибуты |",
        "|---|---|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for index, item in enumerate(rated, 1):
        factors = item["factors"]
        lines.append(
            f"| {index} | `{item['id']}` | {item['status']} | {item['priority']} | "
            f"{item['confidence']} | {factors['impact']} | {factors['volume']} | "
            f"{factors['spread']} | {factors['risk']} | {factors['size']} | "
            f"{', '.join(item['attrs']) or '—'} |")
    lines += ["", "## 2. Атрибуты (порядок реализации)", "",
              "| Атрибут | Покрытая масса | Кандидаты |", "|---|---:|---|"]
    for item in attrs:
        lines.append(f"| `{item['attr']}` | {item['mass']} | "
                     f"{', '.join('`' + name + '`' for name in item['covers'])} |")
    lines += ["", "## 3. Доверие", "",
              "- `high` — есть ratchet-замер экономии на фикстуре;",
              "- `medium` — Tier A/B с оценкой из `research/06-plugin-candidates.md`;",
              "- `low` — только совпадение по семейству (Kilo-истории нет).", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", "--candidates", dest="registry",
                        default=str(REGISTRY))
    parser.add_argument("--kilo", default=None,
                        help="JSON-отчёт scripts/kilo_history_stats.py (E5)")
    parser.add_argument("--coverage", type=float, default=0.95)
    parser.add_argument("--top", type=int, default=0, help="ограничить вывод")
    parser.add_argument("--out", default=None, help="записать Markdown в файл")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    entries = validate_registry(data)
    volumes = load_kilo(args.kilo) if args.kilo else None
    rated = score(entries, family_volume=volumes)
    attrs = select_attrs(rated, args.coverage)
    shown = rated[: args.top] if args.top else rated
    if args.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION,
                          "candidates": shown, "attrs": attrs,
                          "coverage": args.coverage},
                         ensure_ascii=False, indent=2))
    else:
        markdown = render_markdown(shown, attrs, args.coverage)
        if args.out:
            Path(args.out).write_text(markdown + "\n", encoding="utf-8")
        print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""bench_public.py — публичный детерминированный бенчмарк сжатия golden-корпуса.

Берёт все golden-кейсы (`tests/golden/manifests/*.json`) и считает по каждому
плагину и суммарно:

* `raw_bytes` — исходный текст кейса (`input` + `stderr` в UTF-8);
* `view_bytes` — опубликованный view/ответ;
* `saved_pct` — `(raw - view) / raw * 100`;
* `baseline` — простая альтернатива head 100 + tail 50 строк (`… [N lines
  omitted]`), `saved_vs_baseline_pct` — сравнение с ней.

Корпус синтетический (включает пустые/edge-кейсы), единицы — байты, а не
токены провайдера; методика воспроизводима локально: `--check`/`--update`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "golden" / "manifests"
MD_OUT = ROOT / "benchmark" / "18-public-benchmark.md"
JSON_OUT = ROOT / "benchmark" / "18-public-benchmark.json"
SCHEMA = 1
GENERATED = "2026-12-15"
HEAD_LINES = 100
TAIL_LINES = 50


def _baseline_bytes(raw: str) -> int:
    lines = raw.splitlines()
    if len(lines) > HEAD_LINES + TAIL_LINES:
        kept = (lines[:HEAD_LINES]
                + [f"… [{len(lines) - HEAD_LINES - TAIL_LINES} lines omitted]"]
                + lines[-TAIL_LINES:])
        text = "\n".join(kept)
    else:
        text = raw
    return len(text.encode("utf-8"))


def _pct(saved: int, base: int) -> float:
    return round(saved / base * 100.0, 1) if base else 0.0


def build() -> dict:
    rows: dict[str, dict] = {}
    for path in sorted(GOLDEN.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        plugin = data["manifest"]
        row = rows.setdefault(plugin, {
            "plugin": plugin, "cases": 0, "raw_bytes": 0,
            "view_bytes": 0, "baseline_bytes": 0,
        })
        for case in data.get("cases") or []:
            raw = str(case.get("input") or "") + str(case.get("stderr") or "")
            view = str(case.get("view") or "")
            row["cases"] += 1
            row["raw_bytes"] += len(raw.encode("utf-8"))
            row["view_bytes"] += len(view.encode("utf-8"))
            row["baseline_bytes"] += _baseline_bytes(raw)
    plugins = []
    totals = {"cases": 0, "raw_bytes": 0, "view_bytes": 0, "baseline_bytes": 0}
    for name in sorted(rows):
        row = rows[name]
        row["saved_pct"] = _pct(
            row["raw_bytes"] - row["view_bytes"], row["raw_bytes"])
        row["saved_vs_baseline_pct"] = _pct(
            row["baseline_bytes"] - row["view_bytes"], row["baseline_bytes"])
        plugins.append(row)
        for key in totals:
            totals[key] += row[key]
    totals["saved_bytes"] = totals["raw_bytes"] - totals["view_bytes"]
    totals["saved_pct"] = _pct(totals["saved_bytes"], totals["raw_bytes"])
    totals["saved_vs_baseline_bytes"] = (
        totals["baseline_bytes"] - totals["view_bytes"])
    totals["saved_vs_baseline_pct"] = _pct(
        totals["saved_vs_baseline_bytes"], totals["baseline_bytes"])
    return {
        "schema": SCHEMA,
        "generated": GENERATED,
        "method": ("golden corpus bytes: raw=input+stderr, view=published view; "
                   f"baseline=head {HEAD_LINES} + tail {TAIL_LINES} lines with "
                   "omission marker; synthetic edge cases included; bytes, not "
                   "provider tokens; regenerate: scripts/bench_public.py --update"),
        "totals": totals,
        "plugins": plugins,
    }


def render_markdown(report: dict) -> str:
    t = report["totals"]
    lines = [
        "# Публичный бенчмарк сжатия (golden-корпус)",
        "",
        f"Сгенерировано: `{report['generated']}` · схема {report['schema']}.",
        "",
        "## Методика",
        "",
        report["method"],
        "",
        "## Итого",
        "",
        "| Метрика | Значение |",
        "|---|---:|",
        f"| Плагинов | {len(report['plugins'])} |",
        f"| Кейсов | {t['cases']} |",
        f"| Raw bytes | {t['raw_bytes']} |",
        f"| View bytes | {t['view_bytes']} |",
        f"| Saved bytes | {t['saved_bytes']} |",
        f"| **Saved %** | **{t['saved_pct']}%** |",
        f"| Baseline (head/tail) bytes | {t['baseline_bytes']} |",
        f"| Saved vs baseline | {t['saved_vs_baseline_bytes']} "
        f"({t['saved_vs_baseline_pct']}%) |",
        "",
        "## По плагинам",
        "",
        "| Плагин | Кейсов | Raw | View | Saved % | vs head/tail % |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    ordered = sorted(report["plugins"],
                     key=lambda r: (-r["saved_pct"], r["plugin"]))
    for r in ordered:
        lines.append(
            f"| `{r['plugin']}` | {r['cases']} | {r['raw_bytes']} | "
            f"{r['view_bytes']} | {r['saved_pct']}% | "
            f"{r['saved_vs_baseline_pct']}% |")
    lines += [
        "",
        "Ограничения: корпус синтетический и включает пустые/edge-кейсы (поэтому "
        "часть плагинов может иметь невысокую или отрицательную экономию на "
        "отдельных кейсах); это байтовая метрика, а не счёт провайдера; "
        "реальную экономию сессии оценивай по `multi-metrics`/`--gain`.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--update", action="store_true",
                       help="write benchmark/18-public-benchmark.{md,json}")
    group.add_argument("--check", action="store_true",
                       help="verify committed benchmark files are current")
    parser.add_argument("--format", choices=("md", "json"), default="md",
                        help="stdout format when neither --update nor --check")
    parser.add_argument("--out", default=None, help="write to explicit path")
    args = parser.parse_args(argv)
    report = build()
    md = render_markdown(report)
    js = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.update:
        MD_OUT.write_text(md, encoding="utf-8")
        JSON_OUT.write_text(js, encoding="utf-8")
        print(f"public benchmark: updated ({len(report['plugins'])} plugins, "
              f"{report['totals']['saved_pct']}% saved)")
        return 0
    if args.check:
        stale = []
        if not MD_OUT.is_file() or MD_OUT.read_text(encoding="utf-8") != md:
            stale.append(MD_OUT.name)
        if not JSON_OUT.is_file() or JSON_OUT.read_text(encoding="utf-8") != js:
            stale.append(JSON_OUT.name)
        if stale:
            print("public benchmark: stale " + ", ".join(stale)
                  + "; run scripts/bench_public.py --update")
            return 1
        print("public benchmark: ok")
        return 0
    text = js if args.format == "json" else md
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

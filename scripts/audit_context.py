#!/usr/bin/env python3
"""Аудит контекста: сколько байт multi-exec тратит на типовых командах.

Запуск: python3 scripts/audit_context.py [--full]
Печатает размер опубликованного вывода, разбивку по полям и метрики
`_metrics.jsonl`. `--full` измеряет полный формат (`--row full`).
"""
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COMMANDS = [
    ("st", "git status --short"),
    ("lg", "git log --oneline -5"),
    ("grep", "grep -n def multi_cli/exec.py | head -20"),
    ("cat", "sed -n '1,40p' multi_cli/rowview.py"),
    ("echo", "echo hi"),
    ("ls", "ls multi_cli/plugins/git"),
    ("wc", "wc -l multi_cli/exec.py"),
    ("diff", "git diff --stat"),
    ("err", "ls /nonexistent"),
    ("py", "python3 -c 'print(1)'"),
]


def run_batch(full=False):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    env["MULTI_CLI_RESULTS"] = tempfile.mkdtemp(prefix="audit-ctx-")
    env.pop("MULTI_CLI_ROW", None)
    args = [sys.executable, "-m", "multi_cli.exec"]
    if full:
        args += ["--row", "full"]
    for cid, cmd in COMMANDS:
        args += ["--cmd", f"id={cid} :: {cmd}"]
    proc = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True)
    rows, meta = [], {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if "_meta" in obj:
            meta = obj["_meta"]
        else:
            rows.append(obj)
    return rows, meta


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False))


def key_bytes(rows):
    acc = Counter()
    for row in rows:
        for key, value in row.items():
            acc[key] += len(json.dumps({key: value}, ensure_ascii=False)) - 2
    return acc


def channel_bytes(rows):
    acc = Counter()
    for row in rows:
        for channel in ("stdout", "stderr", "read", "view", "binary"):
            if channel in row:
                acc[channel] += len(json.dumps({channel: row[channel]},
                                               ensure_ascii=False)) - 2
    return acc


def raw_bytes(rows):
    total = 0
    for row in rows:
        for channel in ("stdout", "stderr", "read", "binary"):
            meta = row.get(channel)
            if not isinstance(meta, dict):
                continue
            if isinstance(meta.get("text"), str):
                total += len(meta["text"].encode("utf-8"))
            else:
                total += int(meta.get("bytes", 0))
    return total


def path_bytes(rows):
    total = 0
    for row in rows:
        for channel in ("stdout", "stderr", "read", "view", "binary", "errors"):
            meta = row.get(channel)
            if isinstance(meta, dict) and isinstance(meta.get("path"), str):
                total += len(meta["path"])
    return total


def metrics_summary():
    day = ROOT / "cli-results"
    latest = sorted(p for p in day.glob("*/_metrics.jsonl"))
    latest += sorted(p for p in (day / "_metrics").glob("*.jsonl"))
    if not latest:
        return None
    records = [json.loads(x) for x in latest[-1].read_text().splitlines() if x.strip()]
    engine = [r for r in records if "tokens_saved" in r]
    emit = [r for r in records if r.get("kind") == "batch"]
    states = Counter(r.get("state") for r in engine)
    return {
        "engine_records": len(engine),
        "tokens_est": sum(r.get("tokens_est", 0) for r in engine),
        "view_saved": sum(r.get("tokens_saved", 0) for r in engine),
        "batches": len(emit),
        "net_saved": sum(r.get("net_saved", 0) for r in emit),
        "states": dict(states),
    }


def main(argv):
    full = "--full" in argv
    rows, meta = run_batch(full=full)
    total = sum(size(r) for r in rows) + size({"_meta": meta})
    raw = raw_bytes(rows)
    print(f"mode={'full' if full else 'compact'} rows={len(rows)} "
          f"emitted={total}B ({total // 4} tok) raw_output={raw}B "
          f"overhead_vs_raw={total / max(raw, 1):.2f}x")
    print(f"_meta={size({'_meta': meta})}B "
          f"({100 * size({'_meta': meta}) / total:.1f}%) "
          f"paths={path_bytes(rows)}B ({100 * path_bytes(rows) / total:.1f}%)")

    print("\n-- bytes by top-level key --")
    for key, value in key_bytes(rows).most_common():
        print(f"  {key:22} {value:6}B  {100 * value / total:5.1f}%")

    print("\n-- bytes by channel --")
    for key, value in channel_bytes(rows).most_common():
        print(f"  {key:22} {value:6}B  {100 * value / total:5.1f}%")

    print("\n-- per row --")
    for row in rows:
        print(f"  {row['id']:6} row={size(row):5}B "
              f"raw={raw_bytes([row]):6}B "
              f"view={'y' if row.get('view') else 'n'}")

    summary = metrics_summary()
    if summary:
        print("\n-- _metrics.jsonl (последний день) --")
        print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

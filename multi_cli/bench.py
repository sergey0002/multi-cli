"""bench.py — multi-bench: прогоны задач + must_preserve + cost_per_success.

Формат tasks.json:
  [{"id": "t1", "cmd": "echo hello", "must_preserve": ["hello"]}, ...]

Запуск: python -m multi_cli.bench tasks.json [--baseline base.json]
  или tasks.json --ab [--runs N]: команды выполняются дважды на каждый прогон!
Exit: 0 все задачи прошли, 1 есть провалы, 2 ошибка аргументов.
"""
import json
import sys
import uuid
from pathlib import Path

from . import bench_ab, bench_validation, config, exec as exec_mod
from .plugins import _metrics


def run_tasks(tasks: list[dict], cfg: dict | None = None) -> dict:
    bench_validation.validate_tasks(tasks)
    cfg = dict(config.load_settings() if cfg is None else cfg)
    # Bench tasks are independent: references into an earlier task are not
    # evidence that the current task exposes its required facts.
    cfg["dedup"] = {**(cfg.get("dedup") or {}), "enabled": False}
    results = []
    tokens_used = 0
    tokens_raw = 0
    tokens_saved = 0
    passed = 0
    run_id = uuid.uuid4().hex
    for index, t in enumerate(tasks):
        tid = str(t.get("id") or f"task{len(results)}")
        cmd = str(t.get("cmd") or "")
        must = list(t.get("must_preserve") or [])
        # Task IDs are report labels, not spill IDs: using them directly can
        # destroy an earlier user's result when _run_cmd clears its channels.
        row = exec_mod._run_cmd(f"bench-{run_id}-{index}", cmd, cfg)
        stdout, stdout_ok = bench_ab._channel(row, "stdout")
        stderr, stderr_ok = bench_ab._channel(row, "stderr")
        shown, view_ok = bench_ab._presented(row, stdout, stderr)
        channels = bench_ab._fact_channels(row, shown, stdout, stderr)
        missing = bench_ab._missing_facts(must, channels)
        expected_ok = (row.get("exit") == t["expected_exit"] and not row.get("timeout")
                       if "expected_exit" in t else row.get("status") == "ok")
        integrity = {"raw_integrity": stdout_ok and stderr_ok and not row.get("source_error"),
                     "view_integrity": view_ok}
        ok = not missing and expected_ok and all(integrity.values())
        passed += 1 if ok else 0
        # план 19 T6: точный счёт токенов (tiktoken | heuristic)
        raw = (_metrics.tokens_count(stdout.decode("utf-8", errors="replace"))
               + _metrics.tokens_count(stderr.decode("utf-8", errors="replace")))
        effective = (_metrics.tokens_count(shown.decode("utf-8", errors="replace"))
                     if row.get("view") else raw)
        tokens_raw += raw
        tokens_used += effective
        tokens_saved += max(0, raw - effective)
        results.append({
            "id": tid, "ok": ok, "missing": missing, "facts_checked": len(must),
            "status": row.get("status"), "gates": integrity,
            "plugin": (row.get("processing") or {}).get("plugin"),
            "tokens": effective, "tokens_raw": raw,
        })
    n = len(tasks)
    return {
        "tasks": n,
        "passed": passed,
        "tokens_raw": tokens_raw,
        "tokens_used": tokens_used,
        "tokens_saved": tokens_saved,
        "tokens_source": _metrics.tokens_source(),
        "cost_per_success": round(tokens_used / passed, 1) if passed else None,
        "results": results,
    }


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        sys.stdout.write(__doc__)
        return 0
    try:
        tasks_path = argv[0]
        baseline_path = ""
        ab = False
        runs = 1
        seen_flags = set()
        i = 1
        while i < len(argv):
            flag = argv[i]
            if flag in seen_flags:
                raise ValueError(f"duplicate flag {flag}")
            seen_flags.add(flag)
            if flag == "--ab":
                ab = True
                i += 1
            elif flag in ("--baseline", "--runs") and i + 1 < len(argv):
                if flag == "--baseline":
                    baseline_path = argv[i + 1]
                else:
                    runs = int(argv[i + 1])
                i += 2
            else:
                raise ValueError(f"unknown or incomplete flag {flag}")
        if runs < 1 or runs > 100 or ("--runs" in seen_flags and not ab):
            raise ValueError("--runs requires --ab and must be between 1 and 100")
        if ab and baseline_path:
            raise ValueError("--ab cannot be combined with --baseline")
        tasks = json.loads(Path(tasks_path).read_text(encoding="utf-8"))
        bench_validation.validate_tasks(tasks)
        b_cost = 0.0
        if baseline_path:
            import math
            base = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
            if not isinstance(base, dict):
                raise ValueError("baseline must be an object")
            b_cost = float(base.get("cost_per_success", 0))
            if not math.isfinite(b_cost) or b_cost < 0:
                raise ValueError("baseline cost must be finite and nonnegative")
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as e:
        sys.stdout.write(json.dumps(
            {"error": f"bad benchmark input: {e}",
             "hint": "JSON array of {id, cmd, must_preserve}; optional --baseline FILE"},
            ensure_ascii=False) + "\n")
        return 2
    # Validate both inputs before starting any user command.
    if ab:
        from .bench_ab import run_ab
        report = run_ab(tasks, runs)
        payload = json.dumps(report, ensure_ascii=False) + "\n"
        sys.stdout.write(payload)
        _metrics.record_bench("ab", report, len(payload),
                             emitted_tokens=_metrics.tokens_count(payload))
        return 0 if report["passed"] == report["trials"] else 1
    report = run_tasks(tasks)
    if b_cost > 0 and report["cost_per_success"] is not None:
        report["baseline_cost_per_success"] = b_cost
        report["delta_pct"] = round(
            100.0 * (report["cost_per_success"] - b_cost) / b_cost, 1)

    payload = json.dumps(report, ensure_ascii=False) + "\n"
    sys.stdout.write(payload)
    _metrics.record_bench("tasks", report, len(payload),
                          emitted_tokens=_metrics.tokens_count(payload))
    return 0 if report["passed"] == report["tasks"] else 1


def main_entry():
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    main_entry()

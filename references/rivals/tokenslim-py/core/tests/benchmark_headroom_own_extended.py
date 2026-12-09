"""Extended proof-table benchmark: 55 facts on 8 scenario runs.

The original 18-fact table cannot measure a lead bigger than one fact,
so this extends it with the SAME seeded generators:

Set A (seed 20260902, the original 4 scenarios, DENSE facts): quartiles
instead of first/middle/last only — 37 facts on the exact published
proof-table inputs, so the original 18-fact result is a subset.
Set B (seed 20260903, fresh data): the original sparse fact pattern on
newly generated scenarios (code search query "rate limiting middleware")
— 18 facts.

Every fact is extracted from the GENERATED data (never invented) and
asserted present in the input before either tool runs. Headroom runs
with its proof-table method (own count, tool messages only) and the
shared cl100k counter; TokenSlim runs smart_pipeline(budget=2500,
keep_recent=6, query="").

Run:
    ~/workspace/headroom-test-venv/bin/python tests/benchmark_headroom_own_extended.py
Exit code 0 means the run completed (fact misses are results, not errors).
An assertion failure means a chosen fact was NOT in the input — a script bug.
Results are also written to tests/benchmark_headroom_own_extended_results.json.
"""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("HEADROOM_OFFLINE", "1")

sys.path.insert(0, "/home/hatch/workspace/headroom-repo/benchmarks")
sys.path.insert(0, "/home/hatch/workspace/tokenslim/tokenslim/src")
sys.path.insert(0, "/home/hatch/workspace/tokenslim/tokenslim/tests")

from real_world_agent_benchmark import (  # noqa: E402
    create_codebase_exploration_scenario,
    create_issue_triage_scenario,
    create_sre_debugging_scenario,
    generate_github_code_search,
    seed_everything,
)

from benchmark_headroom_own import _tree_file_paths, build_messages, text_of  # noqa: E402
from headroom import CompressConfig, compress  # noqa: E402
from headroom.providers.openai_compatible import (  # noqa: E402
    OpenAICompatibleTokenCounter,
)
from tokenslim import count_messages, smart_pipeline  # noqa: E402

MODEL = "gpt-5.6"
SEED_A = 20260902
SEED_B = 20260903
TS_BUDGET = 2500
TS_KEEP_RECENT = 6


def _quartile_idx(n: int) -> list:
    return [0, n // 4, n // 2, (3 * n) // 4, n - 1]


def _fs_path(matches: list, needle: str) -> str:
    for m in matches:
        if needle in m.get("path", ""):
            return m["path"]
    return matches[len(matches) // 2]["path"]


def pick_facts_dense(label: str, tools: list[dict]) -> list[tuple[str, str]]:
    """37 facts on the seed-20260902 scenarios: quartile sampling."""
    if label == "Code search (100 results)":
        items = tools[0]["result"]["items"]
        facts = [
            (f"sha of code-search item {i}", items[i]["sha"])
            for i in _quartile_idx(len(items))
        ]
        facts += [
            ("repo of code-search item 0", items[0]["repository"]["full_name"]),
            ("repo of code-search item 99", items[99]["repository"]["full_name"]),
        ]
        return facts
    if label == "SRE incident debugging":
        entries = tools[0]["result"]["entries"]
        errors = [e for e in entries if e["level"] == "ERROR"]
        rows = tools[1]["result"]["rows"]
        matches = tools[2]["result"]["matches"]
        facts = [
            (f"trace_id of ERROR log entry {i}", errors[i]["trace_id"])
            for i in _quartile_idx(len(errors))
        ]
        facts += [
            (f"DB row email {i}", rows[i]["email"])
            for i in (0, 50, 100, 150, 199)
        ]
        facts.append(("fs-search path payment_processor",
                      _fs_path(matches, "payment_processor")))
        return facts
    if label == "Codebase exploration":
        tree_paths: list[str] = []
        _tree_file_paths(tools[0]["result"], tree_paths)
        matches = tools[1]["result"]["matches"]
        code_items = tools[2]["result"]["items"]
        facts = [
            (f"filesystem-tree file path (quartile {i})",
             tree_paths[i])
            for i in _quartile_idx(len(tree_paths))
        ]
        facts += [
            ("fs-search path jwt_handler", matches[0]["path"]),
            ("fs-search path payment_processor",
             _fs_path(matches, "payment_processor")),
            ("sha of code-search item 0", code_items[0]["sha"]),
            ("sha of code-search item 99", code_items[99]["sha"]),
            ("fs-search match def line",
             matches[0]["matches"][0]["content"].strip()),
        ]
        return facts
    if label == "GitHub issue triage":
        issues = tools[0]["result"]["items"]
        entries = tools[2]["result"]["entries"]
        errors = [e for e in entries if e["level"] == "ERROR"]
        facts = [
            (f"issue title {i}", issues[i]["title"])
            for i in _quartile_idx(len(issues))
        ]
        facts.append(("sha of code-search item 0",
                      tools[1]["result"]["items"][0]["sha"]))
        facts += [
            (f"trace_id of ERROR log entry {i}", errors[i]["trace_id"])
            for i in (0, len(errors) // 2, len(errors) - 1)
        ]
        return facts
    raise ValueError(label)


def pick_facts_sparse(label: str, tools: list[dict]) -> list[tuple[str, str]]:
    """The original 18-fact pattern, derived from the data (no hardcoding)."""
    if label == "Code search (100 results)":
        items = tools[0]["result"]["items"]
        return [
            ("sha of code-search item 0", items[0]["sha"]),
            ("sha of code-search item 50", items[50]["sha"]),
            ("sha of code-search item 99", items[99]["sha"]),
            ("repo of code-search item 0", items[0]["repository"]["full_name"]),
        ]
    if label == "SRE incident debugging":
        entries = tools[0]["result"]["entries"]
        errors = [e for e in entries if e["level"] == "ERROR"]
        rows = tools[1]["result"]["rows"]
        matches = tools[2]["result"]["matches"]
        return [
            ("trace_id of first ERROR log entry", errors[0]["trace_id"]),
            ("trace_id of middle ERROR log entry", errors[len(errors) // 2]["trace_id"]),
            ("trace_id of last ERROR log entry", errors[-1]["trace_id"]),
            ("DB row email (middle row)", rows[150]["email"]),
            ("fs-search path payment_processor", _fs_path(matches, "payment_processor")),
        ]
    if label == "Codebase exploration":
        tree_paths: list[str] = []
        _tree_file_paths(tools[0]["result"], tree_paths)
        matches = tools[1]["result"]["matches"]
        code_items = tools[2]["result"]["items"]
        return [
            ("filesystem-tree file path (middle)", tree_paths[len(tree_paths) // 2]),
            ("fs-search path jwt_handler", matches[0]["path"]),
            ("sha of code-search item 0", code_items[0]["sha"]),
            ("fs-search match def line", matches[0]["matches"][0]["content"].strip()),
        ]
    if label == "GitHub issue triage":
        issues = tools[0]["result"]["items"]
        entries = tools[2]["result"]["entries"]
        errors = [e for e in entries if e["level"] == "ERROR"]
        return [
            ("issue #1000 title", issues[0]["title"]),
            ("issue #1050 title", issues[50]["title"]),
            ("issue #1099 title", issues[99]["title"]),
            ("sha of code-search item 0", tools[1]["result"]["items"][0]["sha"]),
            ("trace_id of first ERROR log entry", errors[0]["trace_id"]),
        ]
    raise ValueError(label)


def build_set(seed: int, query: str) -> list[tuple[str, list[dict]]]:
    seed_everything(seed)
    return [
        ("Code search (100 results)",
         [generate_github_code_search(query, num_results=100)]),
        ("SRE incident debugging", create_sre_debugging_scenario().tools),
        ("Codebase exploration", create_codebase_exploration_scenario().tools),
        ("GitHub issue triage", create_issue_triage_scenario().tools),
    ]


def run_one(label: str, tools, picker, tok, cfg) -> dict:
    msgs = build_messages(tools)
    input_text = text_of(msgs)
    facts = picker(label, tools)
    for fact_label, fact in facts:
        assert fact in input_text, f"fact not in input ({label}): {fact_label}={fact!r}"
    result = compress(msgs, model=MODEL, config=cfg)
    raw_shared = count_messages(msgs)
    hr_after_shared = count_messages(result.messages)
    ts_out, _ = smart_pipeline(msgs, query="", budget=TS_BUDGET,
                               keep_recent=TS_KEEP_RECENT)
    ts_after = count_messages(ts_out)
    hr_text = text_of(result.messages)
    ts_text = text_of(ts_out)
    hr_kept = [(fl, f in hr_text) for fl, f in facts]
    ts_kept = [(fl, f in ts_text) for fl, f in facts]
    print(f"\n=== {label} ===")
    print(f"raw: {raw_shared} | Headroom -> {hr_after_shared} "
          f"({(raw_shared - hr_after_shared) / raw_shared * 100:.1f}%) | "
          f"TokenSlim -> {ts_after} ({(raw_shared - ts_after) / raw_shared * 100:.1f}%)")
    print(f"facts Headroom: {sum(v for _, v in hr_kept)}/{len(hr_kept)} "
          f"{[fl for fl, v in hr_kept if not v]}")
    print(f"facts TokenSlim: {sum(v for _, v in ts_kept)}/{len(ts_kept)} "
          f"{[fl for fl, v in ts_kept if not v]}")
    return {
        "label": label,
        "raw": raw_shared,
        "hr_after": hr_after_shared,
        "ts_after": ts_after,
        "hr_facts": hr_kept,
        "ts_facts": ts_kept,
    }


def main() -> int:
    tok = OpenAICompatibleTokenCounter(model=MODEL)
    cfg = CompressConfig()
    sets = [
        ("A-dense seed=20260902", build_set(SEED_A, "JWT authentication middleware"), pick_facts_dense),
        ("B-sparse seed=20260903", build_set(SEED_B, "rate limiting middleware"), pick_facts_sparse),
    ]
    all_rows = []
    for set_name, scenarios, picker in sets:
        print(f"\n######## SET {set_name} ########")
        for label, tools in scenarios:
            row = run_one(label, tools, picker, tok, cfg)
            row["set"] = set_name
            all_rows.append(row)
    print("\n######## TOTALS ########")
    for set_name in ("A-dense seed=20260902", "B-sparse seed=20260903"):
        rows = [r for r in all_rows if r["set"] == set_name]
        hr = sum(sum(v for _, v in r["hr_facts"]) for r in rows)
        ts = sum(sum(v for _, v in r["ts_facts"]) for r in rows)
        n = sum(len(r["hr_facts"]) for r in rows)
        raw = sum(r["raw"] for r in rows)
        print(f"{set_name}: facts Headroom {hr}/{n} | TokenSlim {ts}/{n} | "
              f"saved Headroom {(raw - sum(r['hr_after'] for r in rows)) / raw * 100:.1f}% | "
              f"TokenSlim {(raw - sum(r['ts_after'] for r in rows)) / raw * 100:.1f}%")
    hr = sum(sum(v for _, v in r["hr_facts"]) for r in all_rows)
    ts = sum(sum(v for _, v in r["ts_facts"]) for r in all_rows)
    n = sum(len(r["hr_facts"]) for r in all_rows)
    raw = sum(r["raw"] for r in all_rows)
    print(f"GRAND TOTAL: facts Headroom {hr}/{n} | TokenSlim {ts}/{n} | "
          f"saved Headroom {(raw - sum(r['hr_after'] for r in all_rows)) / raw * 100:.1f}% | "
          f"TokenSlim {(raw - sum(r['ts_after'] for r in all_rows)) / raw * 100:.1f}%")
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "benchmark_headroom_own_extended_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"rows": all_rows,
                   "totals": {"headroom_facts": hr, "tokenslim_facts": ts,
                              "n_facts": n, "raw_tokens": raw}}, f, indent=2)
    print(f"results written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

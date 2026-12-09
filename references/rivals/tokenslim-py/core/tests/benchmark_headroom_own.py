"""Headroom's OWN benchmark inputs vs TokenSlim.

Reproduces Headroom's published proof table (benchmarks/index_proof_table.py,
seed 20260902) with the same seeded generators, in the same order, then runs
TokenSlim's smart_pipeline on the exact same message lists.

All token counts use the shared tiktoken cl100k counter
(tokenslim.count_messages), EXCEPT the "Headroom (own count)" column, which
is the proof table's own method (gpt-5.6 TiktokenCounter, tool messages
only). Headroom's published numbers are verified by comparing the recomputed
before/after counts against the proof-table log.

Run:
    ~/workspace/headroom-test-venv/bin/python tests/benchmark_headroom_own.py
Exit code 0 means the run completed (fact misses are results, not errors).
An assertion failure means a chosen fact was NOT in the input — a script bug.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

os.environ.setdefault("HEADROOM_OFFLINE", "1")

sys.path.insert(0, "/home/hatch/workspace/headroom-repo/benchmarks")
sys.path.insert(0, "/home/hatch/workspace/tokenslim/tokenslim/src")

from real_world_agent_benchmark import (  # noqa: E402
    DEFAULT_SEED,
    create_codebase_exploration_scenario,
    create_issue_triage_scenario,
    create_sre_debugging_scenario,
    generate_github_code_search,
    seed_everything,
)

from headroom import CompressConfig, compress  # noqa: E402
from headroom.providers.openai_compatible import (  # noqa: E402
    OpenAICompatibleTokenCounter,
)

from tokenslim import count_messages, smart_pipeline  # noqa: E402

MODEL = "gpt-5.6"
SEED = 20260902
# Prescribed by the task; recorded in the results file.
TS_BUDGET = 2500
TS_KEEP_RECENT = 6
TS_QUERY = ""

PUBLISHED = {
    "Code search (100 results)": (17199, 13597),
    "SRE incident debugging": (55957, 24340),
    "Codebase exploration": (58801, 33895),
    "GitHub issue triage": (46067, 32429),
}


def headroom_version() -> str:
    try:
        from importlib.metadata import version

        return version("headroom-ai")
    except Exception:
        return "unknown"


def repo_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", "/home/hatch/workspace/headroom-repo", "rev-parse", "HEAD"],
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def build_messages(tools: list[dict]) -> list[dict]:
    """Exactly the message list index_proof_table.measure() builds."""
    msgs = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Analyse the tool output and answer."},
    ]
    for i, t in enumerate(tools):
        msgs.append(
            {"role": "tool", "tool_call_id": f"call_{i}", "content": json.dumps(t["result"])}
        )
    return msgs


def text_of(messages: list[dict]) -> str:
    return "\n".join(str(m.get("content", "")) for m in messages)


def _tree_file_paths(node: dict, out: list) -> None:
    if node.get("type") == "file":
        out.append(node["path"])
    for child in node.get("children", []):
        _tree_file_paths(child, out)


def pick_facts(label: str, tools: list[dict]) -> list[tuple[str, str]]:
    """Load-bearing facts extracted from the GENERATED data (not invented).

    Each fact is a string that must occur verbatim in the input text; the
    caller asserts that before checking any tool output.
    """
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
        return [
            ("trace_id of first ERROR log entry", errors[0]["trace_id"]),
            ("trace_id of middle ERROR log entry", errors[len(errors) // 2]["trace_id"]),
            ("trace_id of last ERROR log entry", errors[-1]["trace_id"]),
            ("DB row email user10150", "user10150@example.com"),
            ("fs-search path payment_processor", "src/services/payment_processor.py"),
        ]
    if label == "Codebase exploration":
        tree_paths: list[str] = []
        _tree_file_paths(tools[0]["result"], tree_paths)
        fs_items = tools[1]["result"]["matches"]
        code_items = tools[2]["result"]["items"]
        return [
            ("filesystem-tree file path (middle)", tree_paths[len(tree_paths) // 2]),
            ("fs-search path jwt_handler", "src/auth/jwt_handler.py"),
            ("sha of code-search item 0", code_items[0]["sha"]),
            ("fs-search match def line", "def process_authentication(self, data):"),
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


def main() -> int:
    print(f"headroom-ai version: {headroom_version()}")
    print(f"headroom repo commit: {repo_commit()}")
    print(f"seed={SEED} model={MODEL}")
    print(f"TokenSlim: smart_pipeline(budget={TS_BUDGET}, keep_recent={TS_KEEP_RECENT}, query={TS_QUERY!r})")

    tok = OpenAICompatibleTokenCounter(model=MODEL)
    cfg = CompressConfig()

    # Same order as index_proof_table.py: one seed, then build in fixed order.
    seed_everything(SEED)
    scenarios = [
        (
            "Code search (100 results)",
            [generate_github_code_search("JWT authentication middleware", num_results=100)],
        ),
        ("SRE incident debugging", create_sre_debugging_scenario().tools),
        ("Codebase exploration", create_codebase_exploration_scenario().tools),
        ("GitHub issue triage", create_issue_triage_scenario().tools),
    ]

    rows = []
    for label, tools in scenarios:
        msgs = build_messages(tools)
        input_text = text_of(msgs)

        facts = pick_facts(label, tools)
        for fact_label, fact in facts:
            assert fact in input_text, f"fact not in input ({label}): {fact_label}={fact!r}"

        # --- Headroom, proof-table method (own count, tool messages only) ---
        before_own = sum(tok.count_text(m["content"]) for m in msgs if m["role"] == "tool")
        result = compress(msgs, model=MODEL, config=cfg)
        after_own = sum(
            tok.count_text(m["content"])
            for m in result.messages
            if m.get("role") == "tool" and isinstance(m.get("content"), str)
        )

        # --- Shared tiktoken cl100k counter, full message lists ---
        raw_shared = count_messages(msgs)
        hr_after_shared = count_messages(result.messages)
        ts_out, ts_report = smart_pipeline(
            msgs, query=TS_QUERY, budget=TS_BUDGET, keep_recent=TS_KEEP_RECENT
        )
        ts_after = count_messages(ts_out)

        hr_text = text_of(result.messages)
        ts_text = text_of(ts_out)
        hr_kept = [(fl, f in hr_text) for fl, f in facts]
        ts_kept = [(fl, f in ts_text) for fl, f in facts]

        pub_before, pub_after = PUBLISHED[label]
        reproduced = (before_own == pub_before and after_own == pub_after)

        rows.append(
            {
                "label": label,
                "raw_shared": raw_shared,
                "hr_before_own": before_own,
                "hr_after_own": after_own,
                "hr_saved_own_pct": (before_own - after_own) / before_own * 100,
                "hr_after_shared": hr_after_shared,
                "hr_saved_shared_pct": (raw_shared - hr_after_shared) / raw_shared * 100,
                "ts_after": ts_after,
                "ts_saved_pct": (raw_shared - ts_after) / raw_shared * 100,
                "hr_facts": hr_kept,
                "ts_facts": ts_kept,
                "reproduced": reproduced,
                "ts_report": ts_report,
            }
        )

        print(f"\n=== {label} ===")
        print(f"raw (shared cl100k, full list): {raw_shared}")
        print(f"Headroom own count: {before_own} -> {after_own} "
              f"({(before_own - after_own) / before_own * 100:.1f}%) "
              f"published {pub_before} -> {pub_after} | reproduces: {reproduced}")
        print(f"Headroom shared count: {raw_shared} -> {hr_after_shared} "
              f"({(raw_shared - hr_after_shared) / raw_shared * 100:.1f}%)")
        print(f"TokenSlim shared count: {raw_shared} -> {ts_after} "
              f"({(raw_shared - ts_after) / raw_shared * 100:.1f}%) "
              f"stages: {ts_report}")
        print(f"facts Headroom: {sum(v for _, v in hr_kept)}/{len(hr_kept)} "
              f"{[fl for fl, v in hr_kept if not v]}")
        print(f"facts TokenSlim: {sum(v for _, v in ts_kept)}/{len(ts_kept)} "
              f"{[fl for fl, v in ts_kept if not v]}")

    all_reproduced = all(r["reproduced"] for r in rows)
    print(f"\nPROOF TABLE REPRODUCES EXACTLY: {all_reproduced}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

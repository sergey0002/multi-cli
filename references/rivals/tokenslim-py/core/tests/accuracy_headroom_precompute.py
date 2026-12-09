"""Precompute the Headroom condition for tests/accuracy_eval.py.

Run ONLY in the headroom venv (headroom-ai 0.5.0 is installed there):
    HEADROOM_OFFLINE=1 ~/workspace/headroom-test-venv/bin/python \
        tests/accuracy_headroom_precompute.py

Reads tests/accuracy_eval_dataset.json (written by accuracy_eval.py),
runs headroom.compress() on each item's message list with the same call
the proof-table benchmark uses, and writes
tests/accuracy_headroom_outputs.json as {item_id: [messages]}.

accuracy_eval.py invokes this automatically via subprocess when the
outputs file is missing.
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("HEADROOM_OFFLINE", "1")

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from accuracy_eval import DATASET_JSON, HEADROOM_JSON  # noqa: E402

from headroom import CompressConfig, compress  # noqa: E402


def main() -> int:
    with open(DATASET_JSON) as f:
        items = json.load(f)
    cfg = CompressConfig()
    out: dict[str, list] = {}
    for it in items:
        result = compress(it["messages"], model="gpt-5.6", config=cfg)
        msgs = result.messages
        # The question must survive compression; if it did not, the model
        # genuinely cannot answer — record the fact, do not patch it.
        q = it["question"]
        kept_q = any(q in str(m.get("content", ""))
                     for m in msgs if m.get("role") == "user")
        if not kept_q:
            print(f"WARNING: Headroom dropped the question for {it['id']}")
        out[it["id"]] = msgs
        print(f"{it['id']}: {len(it['messages'])} -> {len(msgs)} messages")
    with open(HEADROOM_JSON, "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote {HEADROOM_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

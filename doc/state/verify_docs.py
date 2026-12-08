#!/usr/bin/env python3
"""Verify that doc/state/*.md matches the current code.

Checks (stdlib only, run from repo root):
  1. every markdown file referenced from README.md exists;
  2. manifest count and plugin names in docs match load_manifests();
  3. DEFAULT_CONFIG key set matches the documented table;
  4. exit codes, samples count, symbol patterns, ratchet registry match code;
  5. every `path.py:LINE` reference in docs resolves to an existing line.

Exit 0 = docs consistent with code; 1 = mismatch (details on stdout).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "doc" / "state"
sys.path.insert(0, str(ROOT))

from multi_cli import EXIT_OK, EXIT_FAIL, EXIT_ARGS, config, symbols  # noqa: E402
from multi_cli.plugins import load_manifests  # noqa: E402

problems: list[str] = []


def check(cond, msg):
    if not cond:
        problems.append(msg)


def text(name):
    return (DOC / name).read_text(encoding="utf-8")


# 1. index links
readme = text("README.md")
for link in re.findall(r"\]\(([0-9A-Za-z_.-]+\.md)\)", readme):
    check((DOC / link).is_file(), f"README link missing: {link}")

# 2. manifests
manifests = load_manifests()
names = {m["name"] for m in manifests}
check(len(manifests) == 51, f"manifest count {len(manifests)} != 51")
catalog = text("06-plugin-catalog.md")
check("51" in catalog, "catalog doc does not state 51 manifests")
for name in sorted(names):
    check(name in catalog, f"catalog missing manifest {name}")
# every prefix spelled in catalog
for m in manifests:
    prefix = " ".join(m["match"]["argv_prefix"])
    if m["name"] != "git/_parent":
        check(prefix in catalog or prefix.replace(" ", "") in catalog.replace(" ", ""),
              f"catalog missing prefix for {m['name']}: {prefix}")

# 3. config
keys = set(config.DEFAULT_CONFIG)
cfg_doc = text("02-cli-config.md") + text("11-data-formats.md")
for key in sorted(keys):
    check(f"`{key}`" in cfg_doc, f"config key undocumented: {key}")
check(len(keys) == 27, f"DEFAULT_CONFIG has {len(keys)} keys, doc says table of 27")
check("treegroup" in keys, "treegroup config key missing")
check("row" in keys, "row config key missing")
check("metrics" in keys, "metrics config key missing")

# 4. constants / counts
check((EXIT_OK, EXIT_FAIL, EXIT_ARGS) == (0, 1, 2), "exit-code constants changed")
samples = [p for p in (ROOT / "tests" / "samples").iterdir() if p.is_dir()]
check(len(samples) == 67, f"samples count {len(samples)} != 67")
check("67" in text("10-testing-quality.md"), "testing doc does not state 67 samples")
check(len(symbols.PATTERNS) == 6, f"symbol patterns {len(symbols.PATTERNS)} != 6")
registry = json.loads((ROOT / "tests" / "ratchet_known_plugins.json").read_text())
check(len(registry) == len(manifests), "ratchet registry != manifest count")
check(set(registry) == names, "ratchet registry names differ from manifests")

# 5. path.py:LINE references
all_text = "\n".join(p.read_text(encoding="utf-8") for p in DOC.glob("*.md"))
by_basename: dict[str, list[Path]] = {}
for f in ROOT.rglob("*.py"):
    if ".git" in f.parts:
        continue
    by_basename.setdefault(f.name, []).append(f)
for ref, line_s in re.findall(r"([A-Za-z0-9_./-]+\.py):(\d+)", all_text):
    line = int(line_s)
    if "/" in ref:
        target = ROOT / ref
    else:
        candidates = by_basename.get(ref, [])
        if len(candidates) != 1:
            continue
        target = candidates[0]
    if not target.is_file():
        problems.append(f"missing file in reference: {ref}")
        continue
    total = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
    if line < 1 or line > total:
        problems.append(f"line out of range: {ref}:{line} (file has {total})")

if problems:
    print("DOC VERIFY: FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("DOC VERIFY: OK")
print(f"  manifests={len(manifests)} config_keys={len(keys)} samples={len(samples)} "
      f"ratchet={len(registry)} symbol_patterns={len(symbols.PATTERNS)}")
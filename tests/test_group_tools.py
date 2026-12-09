"""B3 — tools/group: дерево, group_files, stats; движок и плагин — один builder."""
from __future__ import annotations

import re

import pytest

from multi_cli.plugins import _treegroup
from multi_cli.plugins._doc import OutputDoc
from multi_cli.tools import REGISTRY
from multi_cli.tools.group import build_tree, group_files, stats

LOG = "\n".join([
    "tests/test_a.py::test_one PASSED",
    "tests/test_a.py::test_two FAILED",
    "  assert 1 == 2",
    "tests/test_b.py::test_three PASSED",
    "unrelated line",
    "tests/test_a.py::test_two FAILED",
]) + "\n"

GOLDEN = "tests/test_a.py::test_one (1)\n… +3 nodes → <doc>\n"


def test_tree_golden_counts():
    text, nodes, used, capped = build_tree(
        LOG.encode(), [r"tests/\S+::\w+", r"^\s+assert .*"],
        mode="counts", max_nodes=1, pointer="<doc>")
    assert text == GOLDEN
    assert capped is True
    assert used == {1, 2}
    assert len(nodes) > 1


def test_tree_levels_accept_patterns_or_strings():
    via_str = build_tree(LOG.encode(), [r"tests/\S+::\w+"])[0]
    via_re = build_tree(LOG.encode(), [re.compile(r"tests/\S+::\w+")])[0]
    assert via_str == via_re


def test_engine_and_plugin_share_builder():
    spec = {"levels": [re.compile(r"tests/\S+")], "mode": "counts",
            "max_nodes": 20, "max_lines": 3}
    engine_text = _treegroup.build(LOG.encode(), spec, "<doc>")[0]
    doc = OutputDoc(text=LOG, raw_text=LOG)
    assert doc.tree([r"tests/\S+"]) == engine_text


def test_tree_mode_lines_and_empty():
    text = build_tree(b"a=1\nb=2\n", [r"(\w)="], mode="lines", max_lines=1)[0]
    assert "a (1)" in text and "b (1)" in text and "a=1" in text
    with pytest.raises(ValueError, match="empty tree"):
        build_tree(b"", [r"x"])


def test_group_files_golden():
    out = group_files(["src/a.py", "src/b.py", "src/sub/c.py", "README.md"])
    assert out == ("src/ (3)\n"
                   "  sub/ (1)\n"
                   "    c.py\n"
                   "  a.py\n"
                   "  b.py\n"
                   "README.md\n")


def test_group_files_repeats_and_empty():
    assert group_files([]) == ""
    assert "x.py ×2" in group_files(["x.py", "x.py"])


def test_stats_tokens():
    got = stats("abcd" * 10)
    assert got == {"lines": 1, "bytes": 40, "chars": 40, "tokens": 10}
    assert stats("")["tokens"] == 0


def test_registered_in_registry():
    for name in ("build_tree", "group_files", "stats"):
        assert REGISTRY[name] is {"build_tree": build_tree,
                                  "group_files": group_files,
                                  "stats": stats}[name]

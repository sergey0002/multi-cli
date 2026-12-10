"""B5 — механизмы движка перенесены в tools; старые модули — обёртки."""
from __future__ import annotations

from multi_cli import rerank, symbols
from multi_cli.plugins import _critical, _generic
from multi_cli.tools import REGISTRY, rank, scan, text


def test_old_modules_are_wrappers():
    assert _critical.find_critical is scan.find_critical
    assert _critical.recovery_append is scan.recovery_append
    assert _generic.json_compact is text.json_compact
    assert _generic.ansi_strip is text.ansi_strip
    assert rerank.bm25_rank is rank.bm25_rank
    rows, meta = symbols.scan_text("<doc>", "def foo():\n    pass\n")
    assert rows and meta["total"] == 1


def test_critical_and_recovery():
    assert scan.is_critical("ERROR: boom")
    assert not scan.is_critical("all good")
    missing = scan.missing_critical("ok view", "ERROR one\nERROR two\n")
    assert missing == ["ERROR one", "ERROR two"]
    recovered = scan.recovery_append("digest\n", "ERROR one\n")
    assert "ERROR one" in recovered and "recovered" in recovered


def test_scan_text_symbols(tmp_path):
    src = tmp_path / "s.py"
    src.write_text("def foo():\n    pass\n\nclass Bar:\n    def baz(self):\n        pass\n",
                   encoding="utf-8")
    rows, meta = symbols.scan(str(src))
    assert [r["name"] for r in rows][:2] == ["foo", "Bar"]
    assert meta["total"] == 3  # foo, Bar, baz


def test_bm25_ranks_relevant_first():
    matches = [{"match": "error in parser"},
               {"match": "unrelated text"},
               {"match": "parser error again"}]
    ranked = rank.bm25_rank(matches, ["parser error"])
    assert ranked[0]["match"] in ("error in parser", "parser error again")
    assert "score" in ranked[0]


def test_text_mechanisms_and_registry():
    assert text.ansi_strip("\x1b[31mred\x1b[0m") == "red"
    assert text.json_compact('{ "a" : 1 }') == '{"a":1}'
    assert text.preview("\n".join(str(i) for i in range(300)),
                        {"preview_min_lines": 10, "preview_head": 2,
                         "preview_tail": 1}) is not None
    for op in ("ansi_strip", "json_compact", "preview", "find_critical",
               "recovery_append", "bm25_rank", "scan_text"):
        assert op in REGISTRY

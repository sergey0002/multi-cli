"""B1/B2 — Table: parse/filter/sort/topk/aggregate/to_text + реестр."""
import pytest

from multi_cli.tools import REGISTRY, apply
from multi_cli.tools.table import Table

LINES = [
    "app.py:10: error: boom",
    "app.py:12: error: bang",
    "lib.py:3: error: crash",
    "lib.py:4: warn: slow",
]


def test_parse_named_groups():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    assert table.columns == ["file", "line", "kind", "msg"]
    assert len(table.rows) == 4
    assert table.rows[0]["file"] == "app.py"


def test_parse_requires_named_groups():
    with pytest.raises(ValueError):
        Table.parse(LINES, r"(\w+)")


def test_filter_equality_and_predicate():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    errors = table.filter(kind="error")
    assert len(errors.rows) == 3
    assert all(r["kind"] == "error" for r in errors.rows)
    big = table.filter(line=lambda v: int(v) > 5)
    assert {r["line"] for r in big.rows} == {"10", "12"}


def test_sort_desc_with_tie_break():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    by_line = table.sort("line", desc=True)
    assert by_line.rows[0]["line"] == "12"
    with pytest.raises(KeyError):
        table.sort("nope")


def test_topk_and_limit():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    top = table.topk(2, "line")
    assert [r["line"] for r in top.rows] == ["12", "10"]


def test_aggregate_count_and_callable():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    agg = table.aggregate("file", count="count",
                          lines=lambda rows: sum(int(r["line"]) for r in rows))
    assert agg.columns == ["file", "count", "lines"]
    rows = {r["file"]: r for r in agg.rows}
    assert rows["app.py"] == {"file": "app.py", "count": 2, "lines": 22}
    assert rows["lib.py"] == {"file": "lib.py", "count": 2, "lines": 7}


def test_to_text_deterministic_grid():
    table = Table(["file", "count"],
                  [{"file": "app.py", "count": 2}, {"file": "lib.py", "count": 10}])
    text = table.to_text()
    assert text.splitlines()[0].startswith("file   ")
    assert "-" * 3 in text.splitlines()[1]
    assert "lib.py" in text and "10" in text
    assert text == table.to_text()  # два прогона = один текст
    assert table.to_text(header=False).splitlines()[0].startswith("app.py")


def test_registry_table_ops():
    table = Table.parse(LINES, r"(?P<file>\w+\.py):(?P<line>\d+): (?P<kind>\w+): (?P<msg>.+)")
    assert {"parse", "sort", "topk", "aggregate", "to_text"} <= set(REGISTRY)
    out = apply("to_text", apply("topk", table, 2, "line"))
    assert "12" in out

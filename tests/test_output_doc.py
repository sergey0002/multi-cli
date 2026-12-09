"""A2 — OutputDoc: данные, запросы, дерево, ответ, эмиссия (план 20 §2.3.1)."""
import pytest

from multi_cli.plugins._doc import OutputDoc, estimate_tokens

TEXT = (
    "=== test session starts ===\n"
    "tests/test_a.py ..\n"
    "=== FAILURES ===\n"
    "___ test_bad ___\n"
    "E       assert 1 == 2\n"
    "=== 1 failed, 2 passed in 0.03s ===\n"
)


def make(text: str = TEXT, **kw) -> OutputDoc:
    return OutputDoc(command="pytest -q", argv=("pytest", "-q"),
                     attrs={"mode": "ci"}, text=text, raw_text=text,
                     settings={"view_path": "/tmp/view", "stdout_path": "/tmp/out"},
                     **kw)


def test_fields_and_metrics():
    doc = make()
    assert doc.command == "pytest -q"
    assert doc.argv == ("pytest", "-q")
    assert doc.attr("mode") == "ci"
    assert doc.attr("missing", "d") == "d"
    assert doc.lines[0] == "=== test session starts ==="
    assert doc.chars == len(TEXT)
    assert doc.bytes == len(TEXT.encode())
    assert doc.tokens == estimate_tokens(TEXT)
    assert not doc.is_empty
    assert OutputDoc(text="  ").is_empty


def test_grep_keep_drop():
    doc = make()
    assert doc.grep(r"FAILURES") == ["=== FAILURES ==="]
    assert doc.keep(r"test_a", r"failed") == ["tests/test_a.py ..",
                                              "=== 1 failed, 2 passed in 0.03s ==="]
    assert doc.drop(r"^===") == ["tests/test_a.py ..", "___ test_bad ___",
                                 "E       assert 1 == 2"]


def test_first_last_from_marker_between():
    doc = make()
    assert doc.first(1) == ["=== test session starts ==="]
    assert doc.last(1) == ["=== 1 failed, 2 passed in 0.03s ==="]
    assert doc.from_marker(r"FAILURES")[0] == "=== FAILURES ==="
    assert doc.from_marker(r"no-such") == []
    section = doc.between(r"FAILURES", r"=== .* failed")
    assert section[0] == "=== FAILURES ==="
    assert section[-1] == "E       assert 1 == 2"
    assert doc.between(r"nope") == []


def test_count_counts_extract_findall_numbers():
    doc = make()
    assert doc.count(r"===") == 6
    assert doc.counts(failed=r"(\d+) failed", passed=r"(\d+) passed",
                      errors=r"(\d+) error") == {"failed": 1, "passed": 2,
                                                 "errors": 0}
    assert doc.extract(r"(\d+) passed") == "2"
    assert doc.extract(r"(\d+) passed", default="x") == "2"
    assert doc.extract(r"no-(\d+)", default="x") == "x"
    assert doc.findall(r"test_\w+") == ["test_a", "test_bad"]
    assert doc.numbers(r"(\d+) passed") == [2.0]


def test_group_by_count_by_top_stats():
    doc = make()
    by = doc.group_by(r"^(tests/\w+\.py)")
    assert set(by) == {"tests/test_a.py"}
    assert doc.top(3, r"^(tests/\w+\.py)") == [("tests/test_a.py", 1)]
    st = doc.stats([1, 2, 3, 4])
    assert st["count"] == 4 and st["min"] == 1 and st["max"] == 4
    assert st["p50"] == 2.5
    assert doc.stats([])["count"] == 0


def test_sub_cut_fit_preview_dedup():
    doc = make()
    assert doc.sub(r"===", "---").startswith("--- test session")
    cut = doc.cut_lines(10)
    assert "…[cut]" in cut
    fitted = doc.fit(budget=5)
    assert "tokens omitted" in fitted
    assert doc.fit(budget=10_000) == TEXT
    assert "…" in doc.preview(head=1, tail=1)
    dup = make("a\na\nb\n")
    assert dup.dedup() == ["a ×2", "b"]


def test_engine_reuse_helpers():
    doc = make("ERROR boom\nE       assert 1 == 2\n")
    assert doc.critical() == ["ERROR boom"]
    assert doc.missing_critical("verdict: ok") == ["ERROR boom"]
    assert make().noise(r"^===") == ("tests/test_a.py ..\n___ test_bad ___\n"
                                       "E       assert 1 == 2\n")
    assert doc.strip_ansi("\x1b[31mred\x1b[0m") == "red"
    assert make().relativize() == TEXT  # no abs paths here
    rows = doc.symbols()
    assert isinstance(rows, list)
    assert doc.rank("assert failed", k=2)
    assert doc.rank("", k=2) == []


def test_tree_and_tree_files():
    doc = make("build start\ntarget a\nstep 1\nstep 2\ntarget b\nstep 3\n")
    tree = doc.tree([r"^target \w+", r"^step \d+"])
    assert "target a" in tree and "step 1" in tree
    files = doc.tree_files(["src/a.py", "src/b.py", "src/a.py", "README.md"])
    assert "src/ (3)" in files
    assert "a.py ×2" in files
    assert "README.md" in files
    with pytest.raises(ValueError):
        doc.tree([])


def test_has_where_answer_refuse():
    doc = make()
    assert doc.has(r"FAILURES")
    assert doc.has_any(r"nope", r"assert")
    assert doc.where("view", "stdout", "nope") == {"view": "/tmp/view",
                                                   "stdout": "/tmp/out"}
    out = doc.answer("failed", counts={"failed": 1}, items=["x"],
                     where={"view": "/tmp/view"})
    assert out is doc and doc.verdict == "failed"
    assert doc.where_refs == {"view": "/tmp/view"}
    with pytest.raises(ValueError):
        doc.answer("nope")
    doc.refuse("cannot parse")
    assert doc.kind == "refuse" and doc.text == "" and doc.original == TEXT
    assert doc.refuse_reason == "cannot parse"


def test_replace_with_original_clear():
    doc = make()
    doc.replace("digest")
    assert doc.kind == "digest"
    doc.with_original("digest")
    assert doc.kind == "digest+original" and doc.original == TEXT
    doc.with_original()
    assert doc.kind == "original" and doc.text == ""
    doc.clear_original()
    assert doc.kind == "digest" and doc.original is None
    doc.replace("x")
    doc.with_original("d")
    doc.replace("d2")  # replace keeps original
    assert doc.original == TEXT and doc.kind == "digest+original"


def test_json_compact_and_is_json():
    doc = OutputDoc(text='{"a": 1, "b": [1, 2]}')
    assert doc.is_json
    compact = doc.json_compact()
    assert "a" in compact and "b" in compact
    assert not make().is_json

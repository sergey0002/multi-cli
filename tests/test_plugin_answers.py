"""_answers — канонические ответы плагинов (6.17–6.26): парсеры и отказы."""
from __future__ import annotations

from multi_cli.plugins import _answers
from multi_cli.plugins._doc import OutputDoc


def _doc(text: str, err: str = "", exit: int = 0, status: str = "ok") -> OutputDoc:
    return OutputDoc(text=text, raw_text=text, stderr_text=err,
                     status=status, exit_code=exit,
                     settings={"stdout_path": "/spill/out", "stderr_path": "/spill/err"})


def test_count_invalid_group_returns_default():
    assert _answers._count(r"(?:)", "x", 7) == 7
    assert _answers._count(r"(\d+)", "abc", 3) == 3


def test_items_dedup_and_limit():
    assert _answers._items("a\na\nb\n", (r"^a$", r"^b$"), limit=1) == ["a"]


def test_where_only_when_needed():
    doc = _doc("x" * 100)
    assert _answers._where(doc, errors=True) is None
    assert _answers._where(_doc("y" * 900), errors=True) == {
        "full": "/spill/out", "errors": "/spill/err"}
    assert _answers._where(_doc("y" * 900), truncated=True) == {"full": "/spill/out"}
    doc.settings["stderr_path"] = ""
    assert _answers._where(doc, errors=True, truncated=True) == {"full": "/spill/out"}


def test_head_tail_marker():
    items = [f"i{n}" for n in range(10)]
    assert _answers._head_tail(items, head=2, tail=1) == [
        "i0", "i1", "... 7 lines omitted ...", "i9"]
    assert _answers._head_tail(items, head=20) == items


def test_verdict_failures_pytest_counts_and_items():
    doc = _doc("____ test_x ____\n    assert 0 == 1\n= 3 failed, 10 passed, 2 skipped in 1s =\n",
               exit=1, status="error")
    assert _answers.build("verdict_failures", doc, "test/pytest") is True
    assert doc.verdict == "failed"
    assert doc.answer_counts == {"passed": 10, "failed": 3, "skipped": 2, "errors": 0}
    assert any("assert 0 == 1" in it for it in doc.items)


def test_verdict_failures_jest_go_cargo():
    doc = _doc("FAIL src/a.test.js\nExpected: 42\nTests: 1 failed, 3 passed\n", exit=1)
    _answers.build("verdict_failures", doc, "test/jest")
    assert doc.answer_counts["failed"] == 1
    assert any("Expected: 42" in it for it in doc.items)

    doc = _doc("--- FAIL: TestOrder\n    order_test.go:12: boom\nFAIL example.org/x\n", exit=1)
    _answers.build("verdict_failures", doc, "test/go-test")
    assert doc.answer_counts == {"passed": 0, "failed": 1, "skipped": 0, "errors": 0}
    assert any("order_test.go:12" in it for it in doc.items)

    doc = _doc("test result: FAILED. 2 passed; 1 failed; 3 ignored\nfailures:\n", exit=1)
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.answer_counts == {"passed": 2, "failed": 1, "skipped": 3, "errors": 0}

    doc = _doc("test bad ... FAILED\nthread panicked\n", exit=1)
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.answer_counts["failed"] == 1
    assert any("panicked" in it for it in doc.items)


def test_verdict_failures_lint_tools():
    doc = _doc("src/a.py:1:1: F401 unused\nsrc/a.py:2:1: F401 unused\nFound 2 errors.\n",
               exit=1)
    _answers.build("verdict_failures", doc, "lint/ruff")
    assert doc.answer_counts["errors"] == 2
    assert doc.items == ["src/a.py (2)"]

    doc = _doc("\nsrc/a.js\n  1:4  error  boom  rule\n  2:4  error  bam  rule\n✖ 2 problems (2 errors, 0 warnings)\n",
               exit=1)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert doc.items == ["src/a.js (2)"]

    doc = _doc("src/a.ts(1,2): error TS2322: boom\nFound 1 error.\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/tsc")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("a.py:1: error: boom\nFound 1 error in 1 file\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/mypy")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("[warn] a.js\n[warn] b.js\n", exit=0)
    _answers.build("verdict_failures", doc, "lint/prettier")
    assert doc.verdict == "ok" and doc.answer_counts["skipped"] == 2

    doc = _doc("error: boom\n --> src/main.rs:3:5\n3 |     ^^ expected `()`\nwarning: unused\n",
               exit=1)
    _answers.build("verdict_failures", doc, "lint/clippy")
    assert doc.answer_counts["errors"] == 1
    assert any("src/main.rs:3:5" in it for it in doc.items)
    assert any("expected `()`" in it for it in doc.items)


def test_verdict_failures_generic_build():
    doc = _doc("npm err! code 1\nnpm error boom\n#5 DONE 1.0s\nadded 3 packages\n",
               exit=1)
    _answers.build("verdict_failures", doc, "build/npm-i")
    assert doc.verdict == "failed"
    assert any("added 3 packages" in it for it in doc.items)
    assert any("#5 DONE" in it for it in doc.items)


def test_change_set_status_and_diff_and_stash():
    doc = _doc("## main\n M a.py\nA  b.py\nD  c.py\n?? d.py\n")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts == {"added": 1, "modified": 1, "deleted": 1, "untracked": 1}
    assert doc.items[0] == "## main"          # ветка — тоже факт
    assert "modified a.py" in doc.items

    doc = _doc("diff --git a/x b/x\nnew file mode 100644\n"
               "diff --git a/y b/y\ndeleted file mode 100644\n")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["added"] == 1
    assert doc.answer_counts["deleted"] == 1
    assert doc.answer_counts["modified"] == 0
    assert doc.items == ["added x", "deleted y"]
    assert doc.where_refs == {"full": "/spill/out"}

    doc = _doc("stash@{0}: WIP on main: abc fix\nstash@{1}: WIP on main: def x\n")
    _answers.build("change_set", doc, "git/stash")
    assert doc.answer_counts == {"stashes": 2}


def test_history_formats():
    doc = _doc("commit aaaaaaa\nAuthor: Dev <d@x.io>\nDate:   Mon\n\n    subject zero\n")
    _answers.build("history", doc, "git/log")
    assert doc.answer_counts["commits"] == 1
    assert doc.items == ["aaaaaaa Dev subject zero"]

    doc = _doc("abc1234 oneline subject\n")
    _answers.build("history", doc, "git/log")
    assert doc.items == ["abc1234 oneline subject"]

    doc = _doc("commit abc1234\nAuthor: A <a@x.io>\n\n    fix\n+\n+return 42\n")
    _answers.build("history", doc, "git/show")
    assert any("+return 42" in it for it in doc.items)


def test_ref_push_commit_http():
    doc = _doc("* main\n  dev\n")
    _answers.build("ref_list", doc, "git/branch")
    assert doc.answer_counts == {"refs": 2}

    doc = _doc("   abc..def main -> main\n ! [rejected] dev -> dev (fetch first)\n")
    _answers.build("push_result", doc, "git/push")
    assert doc.answer_counts == {"updated": 1, "rejected": 1, "new": 0}
    assert doc.verdict == "failed"

    doc = _doc("[main abc1234] fix\n 2 files changed, 3 insertions(+), 1 deletion(-)\n"
               " create mode 100644 x.py\n")
    _answers.build("commit_result", doc, "git/commit")
    assert doc.answer_counts == {"files": 2, "insertions": 3, "deletions": 1}
    assert any("fix" in it for it in doc.items)

    doc = _doc("body\n200\n")
    _answers.build("http_result", doc, "build/curl")
    assert doc.answer_counts["http_code"] == 200
    assert doc.answer_counts["bytes"] == len("body\n200\n")


def test_locations_paths_and_refusal():
    doc = _doc("src/a.py:1:foo\nsrc/a.py:2:foo\nsrc/b.py:3:foo\n")
    _answers.build("locations", doc, "search/grep")
    assert doc.answer_counts == {"files": 2, "hits": 3}
    assert doc.items == ["src/a.py (2)", "src/b.py (1)"]

    doc = _doc("src/a.py\nsrc/b.py\n")
    assert _answers.build("locations", doc, "search/find") is True
    assert doc.answer_counts == {"files": 0, "hits": 2}

    doc = _doc("1 failed\n")
    assert _answers.build("locations", doc, "x/y") is False
    assert doc.verdict is None


def test_inventory_and_unknown_slug():
    doc = _doc("# comment\na=1\nb=2\n")
    _answers.build("inventory", doc, "docker/ps")
    assert doc.answer_counts == {"objects": 2}
    assert _answers.build("nope", _doc("x"), "x/y") is False
    assert _answers.SLUGS >= {"http_result", "ref_list"}


def test_where_without_paths_returns_none():
    doc = _doc("y" * 900)
    doc.settings["stdout_path"] = ""
    doc.settings["stderr_path"] = ""
    assert _answers._where(doc, truncated=True) is None


def test_change_set_short_line_and_orphan_modes():
    doc = _doc("x\n")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts == {"added": 0, "modified": 0, "deleted": 0,
                                 "untracked": 0}

    doc = _doc("new file mode 100644\n")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["added"] == 0


def test_push_result_new_branch():
    doc = _doc(" * [new branch] dev -> origin/dev\n")
    _answers.build("push_result", doc, "git/push")
    assert doc.answer_counts == {"updated": 0, "rejected": 0, "new": 1}


def test_change_set_diff_without_path():
    doc = _doc("diff --git a/ b/\n")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 0
    assert doc.items is None


def test_error_lines_limit():
    text = "\n".join(f"error: boom {i}" for i in range(300))
    assert len(_answers._error_lines(text)) == 200


def test_ref_list_and_inventory_failure_reason():
    doc = _doc("", err="fatal: bad ref\n", exit=1, status="error")
    _answers.build("ref_list", doc, "git/branch")
    assert doc.verdict == "failed"
    assert doc.items == ["fatal: bad ref"]

    doc = _doc("", exit=1, status="error")      # провал без вывода
    _answers.build("ref_list", doc, "git/branch")
    assert doc.verdict == "failed" and doc.items is None

    doc = _doc("", err="error: no containers\n", exit=1, status="error")
    _answers.build("inventory", doc, "docker/ps")
    assert doc.verdict == "failed"
    assert doc.items == ["error: no containers"]

    doc = _doc("", exit=1, status="error")
    _answers.build("inventory", doc, "docker/ps")
    assert doc.verdict == "failed" and doc.items is None

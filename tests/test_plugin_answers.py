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
        "i0", "i1", "… [7 lines omitted]", "i9"]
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
    assert doc.items == ["src/a.py:1:1: F401 unused",
                         "src/a.py:2:1: F401 unused"]

    doc = _doc("\nsrc/a.js\n  1:4  error  boom  rule\n  2:4  error  bam  rule\n✖ 2 problems (2 errors, 0 warnings)\n",
               exit=1)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert doc.items == ["src/a.js:1:4 error boom  rule",
                         "src/a.js:2:4 error bam  rule"]

    doc = _doc("src/a.ts(1,2): error TS2322: boom\nFound 1 error.\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/tsc")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("a.py:1: error: boom\nFound 1 error in 1 file\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/mypy")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("[warn] a.js\n[warn] b.js\n", exit=0)
    _answers.build("verdict_failures", doc, "lint/prettier")
    assert doc.verdict == "failed" and doc.answer_counts["warnings"] == 2
    assert doc.answer_counts["skipped"] == 0 and doc.answer_counts["failed"] == 1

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
    doc.argv = ("git", "stash", "list")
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
    assert doc.answer_counts["bytes"] == len("body")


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
    assert len(_answers._error_lines(text)) == 300
    assert len(_answers._error_lines(text, limit=200)) == 200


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


def test_count_last():
    assert _answers._count_last(r"(\d+) passed", "1 passed\n5 passed\n") == 5
    assert _answers._count_last(r"(\d+) passed", "none", 7) == 7
    assert _answers._count_last(r"(\D+)", "abc", 7) == 7


def test_pytest_coverage_header_is_not_failure():
    doc = _doc("............\n___ coverage: platform linux ___\n3620 passed in 1s\n")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert doc.verdict == "ok"
    assert doc.answer_counts["passed"] == 3620 and doc.answer_counts["failed"] == 0


def test_pytest_coverage_gate_failure_item():
    doc = _doc("3620 passed in 1s\n"
               "FAIL Required test coverage of 100% not reached. Total coverage: 99.00%\n")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert doc.verdict == "failed" and doc.answer_counts["errors"] == 1
    assert any("Required test coverage" in it for it in doc.items)


def test_pytest_header_fallback_without_summary():
    doc = _doc("____ test_x ____\nassert 0\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert doc.verdict == "failed" and doc.answer_counts["failed"] >= 1


def test_go_test_nonverbose_counts_packages():
    doc = _doc("ok example.com/a 0.1s\nok example.com/b (cached)\n")
    _answers.build("verdict_failures", doc, "test/go-test")
    assert doc.answer_counts["passed"] == 2


def test_cargo_test_multiple_binaries_sum():
    doc = _doc("test result: ok. 3 passed; 0 failed; 1 ignored\n"
               "test result: FAILED. 2 passed; 1 failed\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.answer_counts["passed"] == 5
    assert doc.answer_counts["failed"] == 1
    assert doc.answer_counts["skipped"] == 1


def test_unittest_ok_with_skipped_not_double_counted():
    doc = _doc("Ran 5 tests in 0.1s\nOK (skipped=2)\n")
    _answers.build("verdict_failures", doc, "test/unittest")
    assert doc.answer_counts["passed"] == 3 and doc.answer_counts["skipped"] == 2


def test_node_test_spec_reporter():
    doc = _doc("✔ a\n✖ b\nℹ pass 1\nℹ fail 1\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/node-test")
    assert doc.answer_counts["passed"] == 1 and doc.answer_counts["failed"] == 1


def test_change_set_status_rename_and_unmerged():
    doc = _doc("R  old.py -> new.py\nUU conflict.py\nC  src.py -> dst.py\nT  link.py\n")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["unmerged"] == 1
    assert doc.answer_counts["modified"] == 2
    assert doc.answer_counts["added"] == 1
    assert any(it.startswith("unmerged conflict.py") for it in doc.items)


def test_change_set_diff_added_file_stats():
    text = ("diff --git a/new.py b/new.py\nnew file mode 100644\n"
            "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,2 @@\n+a\n+b\n"
            "diff --git a/old.py b/old.py\n--- a/old.py\n+++ b/old.py\n"
            "@@ -1 +1 @@\n-x\n+y\n")
    doc = _doc(text)
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["added"] == 1 and doc.answer_counts["modified"] == 1
    assert any("added new.py +2" in it for it in doc.items)


def test_history_blame_lines_count():
    doc = _doc("abc1234 (Alice 2025-01-01 1) def f():\n"
               "abc1234 (Alice 2025-01-01 2) return 1\n")
    _answers.build("history", doc, "git/blame")
    assert doc.answer_counts == {"lines": 2}


def test_http_500_verdict_failed():
    doc = _doc('{"error":"boom"}\n500\n')
    _answers.build("http_result", doc, "build/curl")
    assert doc.verdict == "failed" and doc.answer_counts["http_code"] == 500


def test_sorted_counts_order():
    assert _answers._sorted_counts({"b.py": 1, "a.py": 3, "c.py": 1}) == [
        "a.py (3)", "b.py (1)", "c.py (1)"]


def test_ruff_warnings_key_and_sorting():
    doc = _doc("b.py:1:1: F401 x\na.py:1:1: F401 y\na.py:2:1: F401 z\n"
               "Found 3 errors.\nFound 1 warning.\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/ruff")
    assert doc.items == ["b.py:1:1: F401 x", "a.py:1:1: F401 y",
                         "a.py:2:1: F401 z"]
    assert doc.answer_counts["warnings"] == 1 and doc.answer_counts["skipped"] == 0


def test_where_present_when_items_exceed_render_limit():
    text = "\n".join(f"error: boom {i}" for i in range(30))
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "build/cargo-build")
    assert doc.where_refs and doc.where_refs.get("full") == "/spill/out"


def test_script_result_items_not_silently_capped():
    text = "\n".join(f"error: boom {i}" for i in range(25))
    doc = _doc(text, exit=1, status="error")
    _answers.build("script_result", doc, "script/python-file")
    assert len(doc.items) == 25


def test_script_result_exit_zero_with_error_words_is_ok():
    doc = _doc("report: 3 failed checks\nall done\n")
    assert _answers.build("script_result", doc, "script/python-file") is False
    assert doc.provenance.get("content_delivery") is True
    assert doc.verdict is None


def test_change_set_diff_rename_and_copy():
    text = ("diff --git a/old.py b/new.py\nsimilarity index 90%\n"
            "rename from old.py\nrename to new.py\n--- a/old.py\n+++ b/new.py\n"
            "@@ -1 +1 @@\n-a\n+b\n"
            "diff --git a/src.py b/dst.py\nsimilarity index 90%\n"
            "copy from src.py\ncopy to dst.py\n")
    doc = _doc(text)
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 1 and doc.answer_counts["added"] == 1
    assert any(it.startswith("renamed old.py -> new.py") for it in doc.items)
    assert any(it.startswith("copied src.py -> dst.py") for it in doc.items)


def test_pytest_items_one_per_test():
    text = "".join(f"____ test_f{i} ____\nE       assert {i} == 999\n" for i in range(30))
    text += "= 30 failed, 1 passed in 1s =\n"
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert len(doc.items) == 30
    assert doc.items[0].startswith("test_f0: assert 0 == 999")
    assert all(it.startswith("test_f") for it in doc.items)


def test_pytest_items_fallback_short_summary():
    doc = _doc("FAILED tests/test_x.py::test_y - assert boom\n1 failed in 0.1s\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert doc.items == ["tests/test_x.py::test_y: assert boom"]


def test_pytest_items_fallback_assert_only():
    doc = _doc("assert boom happened\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/pytest")
    assert doc.items and "assert boom" in doc.items[0]


def test_jest_items_grouped_per_suite():
    doc = _doc("FAIL src/a.test.js\n  Expected: 42\n  Received: 41\n"
               "FAIL src/b.test.js\n  Expected: 1\nTests: 2 failed\n", exit=1)
    _answers.build("verdict_failures", doc, "test/jest")
    assert len(doc.items) == 2
    assert "Expected: 42" in doc.items[0] and "Received: 41" in doc.items[0]


def test_jest_items_fallback_no_fail_lines():
    doc = _doc("● isolated test\nExpected: 1\n", exit=1)
    _answers.build("verdict_failures", doc, "test/jest")
    assert any("isolated test" in it for it in doc.items)


def test_go_items_grouped_per_test():
    doc = _doc("--- FAIL: TestA\n    a_test.go:1: boom\n--- FAIL: TestB\n"
               "    b_test.go:2: bang\nFAIL\n", exit=1)
    _answers.build("verdict_failures", doc, "test/go-test")
    assert doc.items == ["TestA: a_test.go:1: boom", "TestB: b_test.go:2: bang"]


def test_go_items_fallback_build_failed():
    doc = _doc("# example.com/x\nFAIL example.com/x [build failed]\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/go-test")
    assert any("FAIL example.com/x" in it for it in doc.items)


def test_unquote_git_path_variants():
    assert _answers._unquote_git_path('"caf\\303\\251.py"') == "café.py"
    assert _answers._unquote_git_path('"a\\"b.py"') == 'a"b.py'
    assert _answers._unquote_git_path("plain.py") == "plain.py"
    assert _answers._display_path('"old name" -> "new name"') == "old name -> new name"
    assert _answers._display_path("old.py -> new.py") == "old.py -> new.py"
    assert _answers._display_path('"only.py"') == "only.py"


def test_change_set_status_long_format():
    text = ("On branch main\n"
            "Changes to be committed:\n"
            "\tnew file:   added.py\n"
            "\tmodified:   staged.py\n"
            "Changes not staged for commit:\n"
            "\tmodified:   work.py\n"
            "\tdeleted:    gone.py\n"
            "Untracked files:\n"
            "\tfresh.py\n"
            "Ignored files:\n"
            "\tskip.log\n")
    doc = _doc(text)
    doc.argv = ("git", "status")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["added"] == 1
    assert doc.answer_counts["modified"] == 2
    assert doc.answer_counts["deleted"] == 1
    assert doc.answer_counts["untracked"] == 1
    assert "ignored skip.log" in doc.items


def test_change_set_status_porcelain_v2_and_ignored():
    text = ("# branch.head main\n"
            "1 .M N... 100644 100644 100644 abc1234 abc1234 work.py\n"
            "2 R. N... 100644 100644 100644 abc1234 abc1234 new.py\told.py\n"
            "u UU N... 100644 100644 100644 100644 abc1234 abc1234 abc1234 conf.py\n"
            "!! ignored.log\n")
    doc = _doc(text)
    doc.argv = ("git", "status", "--porcelain=v2", "-b")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["modified"] == 2
    assert doc.answer_counts["unmerged"] == 1
    assert "renamed old.py -> new.py" in doc.items
    assert "ignored ignored.log" in doc.items


def test_change_set_status_quoted_paths():
    doc = _doc('?? "caf\\303\\251.py"\nR  "old name" -> "new name"\n')
    doc.argv = ("git", "status")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["untracked"] == 1
    assert doc.answer_counts["modified"] == 1
    assert "untracked café.py" in doc.items
    assert "renamed old name -> new name" in doc.items


def test_change_set_diff_numstat_and_friends():
    doc = _doc("3\t2\ta.py\n-\t-\tbin.png\n")
    doc.argv = ("git", "diff", "--numstat")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts == {"files": 2, "insertions": 3, "deletions": 2}

    doc = _doc(" 1 file changed, 2 insertions(+), 1 deletion(-)\n")
    doc.argv = ("git", "diff", "--shortstat")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts == {"files": 1, "insertions": 2, "deletions": 1}

    doc = _doc("a.py\nb.py\n")
    doc.argv = ("git", "diff", "--name-only")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts == {"files": 2}
    assert doc.items == ["a.py", "b.py"]

    doc = _doc("M\ta.py\nR100\told.py\tnew.py\nC75\tsrc.py\tdst.py\nT\tlink.py\nU\tconf.py\n")
    doc.argv = ("git", "diff", "--name-status")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 3
    assert doc.answer_counts["added"] == 1
    assert doc.answer_counts["unmerged"] == 1
    assert "copied src.py -> dst.py" in doc.items
    assert "retyped link.py" in doc.items

    doc = _doc(" create mode 100644 x.py\n delete mode 100644 y.py\n rename old.py => new.py\n")
    doc.argv = ("git", "diff", "--summary")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["added"] == 1
    assert doc.answer_counts["deleted"] == 1
    assert doc.answer_counts["modified"] == 1


def test_change_set_diff_quoted_header_and_typechange():
    text = ('diff --git "a/caf\\303\\251.txt" "b/caf\\303\\251.txt"\n'
            "old mode 100644\nnew mode 100755\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n")
    doc = _doc(text)
    doc.argv = ("git", "diff")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 1
    assert any(it.startswith("retyped café.txt") for it in doc.items)


def test_change_set_stash_subcommands_refused():
    for argv in (("git", "stash", "pop"), ("git", "stash"), ("git", "stash", "-m", "msg", "apply")):
        doc = _doc("CONFLICT (content): Merge conflict in a.py\n", exit=1, status="error")
        doc.argv = argv
        assert _answers.build("change_set", doc, "git/stash") is False


def test_history_graph_custom_and_stat():
    doc = _doc("* abc1234 graph subject\n* def5678 second\n")
    _answers.build("history", doc, "git/log")
    assert doc.answer_counts["commits"] == 2

    doc = _doc("abc1234|Alice|Pipe subject\n")
    doc.argv = ("git", "log", "--format=%H|%an|%s")
    _answers.build("history", doc, "git/log")
    assert doc.answer_counts["commits"] == 1

    doc = _doc("commit abc1234\nAuthor: A <a@x.io>\n\n    subj\n\n"
               " src/a.py | 2 +-\n src/b.py | 1 +\n 2 files changed\n")
    _answers.build("history", doc, "git/show")
    assert doc.answer_counts.get("files") == 2
    assert any("src/a.py" in it for it in doc.items)


def test_history_blame_porcelain():
    sha1, sha2 = "a1" * 20, "b2" * 20
    text = ("\tcontent without header\n"
            f"{sha1} 1 1 1\n"
            "author Alice\n"
            "filename src/a.py\n"
            "\thello world\n"
            f"{sha2} 2 2 1\n"
            "author Bob\n"
            "filename src/a.py\n"
            "\tsecond line\n")
    doc = _doc(text)
    doc.argv = ("git", "blame", "--porcelain", "src/a.py")
    _answers.build("history", doc, "git/blame")
    assert doc.answer_counts == {"lines": 2}
    assert doc.items[0].startswith("a1a1a1a hello world")


def test_ref_list_remote_v_and_detached_and_mutating():
    doc = _doc("origin\thttps://x/r.git (fetch)\norigin\thttps://x/r.git (push)\n"
               "upstream\thttps://y/r.git (fetch)\nupstream\thttps://y/r.git (push)\n")
    doc.argv = ("git", "remote", "-v")
    _answers.build("ref_list", doc, "git/remote")
    assert doc.answer_counts == {"refs": 2}

    doc = _doc("* (HEAD detached at abc1234)\n  main\n")
    doc.argv = ("git", "branch")
    _answers.build("ref_list", doc, "git/branch")
    assert doc.answer_counts == {"refs": 1}

    doc = _doc("Deleted branch dev (was abc123).\n")
    doc.argv = ("git", "branch", "-d", "dev")
    assert _answers.build("ref_list", doc, "git/branch") is False

    doc = _doc("origin\n")
    doc.argv = ("git", "remote", "add", "upstream", "https://y/r.git")
    assert _answers.build("ref_list", doc, "git/remote") is False


def test_push_deleted_uptodate_and_reason():
    doc = _doc("", err=" - [deleted]         dev\n")
    doc.argv = ("git", "push", "origin", ":dev")
    _answers.build("push_result", doc, "git/push")
    assert doc.answer_counts["deleted"] == 1
    assert any("[deleted]" in it for it in doc.items)

    doc = _doc("", err="Everything up-to-date\n")
    _answers.build("push_result", doc, "git/push")
    assert doc.items == ["Everything up-to-date"]

    doc = _doc("", err="remote: error: hook declined\n ! [remote rejected] main -> main\n")
    _answers.build("push_result", doc, "git/push")
    assert doc.answer_counts["rejected"] == 1
    assert any("hook declined" in it for it in doc.items)


def test_commit_status_lines_and_plain_stderr():
    doc = _doc("Changes not staged for commit:\n\tmodified:   a.py\n\tnew file:   b.py\n",
               exit=1, status="error")
    _answers.build("commit_result", doc, "git/commit")
    assert doc.answer_counts["files"] == 2
    assert "modified a.py" in doc.items
    assert "added b.py" in doc.items

    doc = _doc("", err="src/x.py:1:1: F401 'os' imported but unused\n", exit=1, status="error")
    _answers.build("commit_result", doc, "git/commit")
    assert any("F401" in it for it in doc.items)


def test_inventory_header_json_and_stderr_verdict():
    doc = _doc("NAME READY STATUS\npod-a 1/1 Running\n")
    _answers.build("inventory", doc, "kubectl")
    assert doc.answer_counts == {"objects": 1}

    doc = _doc("No resources found in default namespace.\n")
    _answers.build("inventory", doc, "kubectl")
    assert doc.answer_counts == {"objects": 0}

    doc = _doc('[{"number":1},{"number":2}]\n')
    doc.argv = ("gh", "pr", "list", "--json", "number")
    _answers.build("inventory", doc, "gh/pr")
    assert doc.answer_counts == {"objects": 2}

    doc = _doc('{"number":1}\n')
    _answers.build("inventory", doc, "gh/pr")
    assert doc.answer_counts == {"objects": 1}

    doc = _doc("[not json\n")
    _answers.build("inventory", doc, "gh/pr")
    assert doc.answer_counts == {"objects": 1}

    doc = _doc("proj@1 /p\nmissing@1\n", err="npm error code ELSPROBLEMS\n")
    _answers.build("inventory", doc, "pkg/npm-ls")
    assert doc.verdict == "failed"
    assert doc.answer_counts == {"objects": 2}


def test_http_marker_unknown_and_bytes():
    doc = _doc("body\n__MC_HTTP__:500\n", err="curl: progress junk\n")
    _answers.build("http_result", doc, "build/curl")
    assert doc.verdict == "failed"
    assert doc.answer_counts == {"http_code": 500, "bytes": 4}

    doc = _doc("only body\n")
    _answers.build("http_result", doc, "build/curl")
    assert doc.verdict == "unknown"
    assert doc.answer_counts["http_code"] == 0

    doc = _doc("404\n")
    _answers.build("http_result", doc, "build/curl")
    assert doc.verdict == "unknown"


def test_eslint_unix_compact_and_summary_counts():
    doc = _doc("/p/a.js:1:1: Unexpected var. [Error/no-var]\n"
               "/p/a.js:2:1: msg. [Warning/rule]\n", exit=0)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert doc.answer_counts["errors"] == 1
    assert doc.answer_counts["warnings"] == 1
    assert any("/p/a.js:1:1 error" in it for it in doc.items)

    doc = _doc("/p/a.js: line 1, col 1, Error - msg (rule)\n", exit=0)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("Handles 3 errors badly\n\n/p/a.js\n  1:1  error  x  r\n"
               "\n✖ 1 problem (1 error, 0 warnings)\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("/my proj/a.js\n  1:1  error  boom  rule\n"
               "\n✖ 1 problem (1 error, 0 warnings)\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/eslint")
    assert any(it.startswith("/my proj/a.js:1:1 error") for it in doc.items)


def test_ruff_full_format_and_no_fixable_warnings():
    doc = _doc("error[F401]: `os` imported but unused\n --> a.py:1:1\n"
               "  |\n1 | import os\n  |        ^^\nFound 1 error.\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/ruff")
    assert doc.items == ["a.py:1:1 F401 `os` imported but unused"]

    doc = _doc("error[F401]: msg\nno location here\nFound 1 error.\n", exit=1)
    _answers.build("verdict_failures", doc, "lint/ruff")
    assert doc.answer_counts["errors"] == 1

    doc = _doc("a.py:1:1: F401 x\nFound 1 error.\n[*] 1 fixable with the --fix option.\n",
               exit=1)
    _answers.build("verdict_failures", doc, "lint/ruff")
    assert "warnings" not in doc.answer_counts


def test_tsc_pretty_and_global_errors():
    doc = _doc("src/a.ts:1:5 - error TS2322: boom\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "lint/tsc")
    assert doc.answer_counts["errors"] == 1
    assert any("TS2322" in it for it in doc.items)

    doc = _doc("error TS5083: Cannot read file x\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "lint/tsc")
    assert doc.answer_counts["errors"] == 1


def test_prettier_error_lines_and_summary():
    doc = _doc("", err="[error] a.js: SyntaxError: Unexpected token (1:2)\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "lint/prettier")
    assert doc.answer_counts["errors"] == 1
    assert any("[error]" in it for it in doc.items)

    doc = _doc("", err="[warn] a.js\n[warn] Code style issues found in 1 file.\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "lint/prettier")
    assert doc.answer_counts["warnings"] == 1
    assert doc.answer_counts["failed"] == 1


def test_rust_summary_not_double_counted():
    doc = _doc("error[E0308]: mismatched\nerror: could not compile `x` due to 1 previous error\n",
               err="warning: unused\nwarning: `x` generated 1 warning\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "lint/clippy")
    assert doc.answer_counts["errors"] == 1
    assert doc.answer_counts.get("warnings", 0) == 1


def test_npm_boilerplate_and_warn():
    doc = _doc("", err="npm error code ERESOLVE\nnpm error ERESOLVE unable to resolve\n"
               "npm error A complete log of this run can be found in: /root/.log\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "build/npm-i")
    assert doc.answer_counts["errors"] == 1
    assert not any("complete log" in it for it in doc.items)

    doc = _doc("added 1 package in 1s\n", err="npm warn deprecated foo@1.0\n", exit=0)
    _answers.build("verdict_failures", doc, "build/npm-i")
    assert doc.answer_counts.get("warnings", 0) == 1
    assert doc.verdict == "ok"


def test_npm_run_ts_line_and_pipe():
    doc = _doc("src/a.ts(1,2): error TS2322: boom\n",
               err="npm error code 1\nnpm error command failed\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "build/npm-run")
    assert doc.answer_counts["errors"] == 1
    assert any("TS2322" in it for it in doc.items)

    doc = _doc("ERROR in ./src/index.js\nwebpack failure\n", exit=0)
    _answers.build("verdict_failures", doc, "build/npm-run")
    assert doc.verdict == "failed"


def test_pip_subprocess_single_error():
    doc = _doc("Collecting x\n",
               err="error: subprocess-exited-with-error\n"
                   "× pip subprocess to install build dependencies did not run successfully.\n"
                   "ERROR: Failed building wheel for x\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "pkg/pip-install")
    assert doc.answer_counts["errors"] == 1
    assert any("did not run successfully" in it for it in doc.items)


def test_unittest_items_grouped_and_xfail_counts():
    doc = _doc("FAIL: test_x (m.T)\n" + "-" * 70 + "\nTraceback (most recent call last):\n"
               '  File "x.py", line 1, in test_x\n'
               "ValueError: bad value\n\nRan 1 test\nFAILED (failures=1)\n",
               exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/unittest")
    assert doc.items == ["FAIL: test_x (m.T): ValueError: bad value"]

    doc = _doc("Ran 3 tests in 0.1s\nOK (expected failures=1, unexpected successes=1)\n")
    _answers.build("verdict_failures", doc, "test/unittest")
    assert doc.answer_counts["passed"] == 1
    assert doc.answer_counts["failed"] == 1
    assert doc.verdict == "failed"

    doc = _doc("Ran 1 test in 0.1s\nOK (expected failures=1)\n")
    _answers.build("verdict_failures", doc, "test/unittest")
    assert doc.verdict == "ok"
    assert doc.answer_counts["passed"] == 0


def test_node_summary_zero_is_authoritative():
    doc = _doc("ok 1 - a # SKIP\nok 2 - b # SKIP\n# pass 0\n# skipped 2\n")
    _answers.build("verdict_failures", doc, "test/node-test")
    assert doc.answer_counts["passed"] == 0
    assert doc.answer_counts["skipped"] == 2
    assert doc.verdict == "ok"

    doc = _doc("not ok 2 - b # TODO\n# fail 0\n# todo 1\n")
    _answers.build("verdict_failures", doc, "test/node-test")
    assert doc.answer_counts["failed"] == 0
    assert doc.verdict == "ok"

    doc = _doc("# cancelled 1\n# fail 0\n", exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/node-test")
    assert doc.answer_counts["errors"] == 1


def test_cargo_items_one_per_failure():
    text = ("test tests::x ... FAILED\n"
            "\n---- tests::x stdout ----\nthread 'tests::x' panicked at src/lib.rs:3:5:\n"
            "assertion `left == right` failed\n left: 1\n right: 2\n"
            "\nfailures:\n    tests::x\n\ntest result: FAILED. 0 passed; 1 failed\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.items == ["tests::x: assertion `left == right` failed"]


def test_display_path_unterminated_quote():
    result = _answers._display_path('"unterminated')
    assert result.endswith("unterminated")


def test_unittest_assert_fallback_item():
    text = ("FAIL: test_x (m.T)\n" + "-" * 70 + "\nTraceback (most recent call last):\n"
            '  File "x.py", line 1, in test_x\n'
            "    assert 1 == 2\n\nRan 1 test\nFAILED (failures=1)\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/unittest")
    assert doc.items == ["FAIL: test_x (m.T): assert 1 == 2"]


def test_cargo_items_missing_block_and_reason():
    # Имя из failures без stdout-блока.
    text = ("test tests::x ... FAILED\n\nfailures:\n    tests::x\n\n"
            "test result: FAILED. 0 passed; 1 failed\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.items == ["tests::x"]

    # Блок есть, но без panicked/assertion — item только с именем.
    text = ("---- tests::x stdout ----\nsome plain output\n\nfailures:\n"
            "    tests::x\n\ntest result: FAILED. 0 passed; 1 failed\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.items == ["tests::x"]

    # Assertion-строка раньше panicked.
    text = ("---- tests::x stdout ----\nassertion `left == right` failed\n left: 1\n"
            "\nfailures:\n    tests::x\n\ntest result: FAILED. 0 passed; 1 failed\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.items == ["tests::x: assertion `left == right` failed"]

    # Список failures без пустой строки перед "test result:".
    text = ("\nfailures:\n    tests::x\n    tests::y\n"
            "test result: FAILED. 0 passed; 2 failed\n")
    doc = _doc(text, exit=1, status="error")
    _answers.build("verdict_failures", doc, "test/cargo-test")
    assert doc.items == ["tests::x", "tests::y"]


def test_stash_flag_before_list():
    doc = _doc("stash@{0}: WIP on main: abc fix\n")
    doc.argv = ("git", "stash", "--index", "list")
    _answers.build("change_set", doc, "git/stash")
    assert doc.answer_counts == {"stashes": 1}


def test_numstat_malformed_line_skipped():
    doc = _doc("3\t2\ta.py\nweird line\n")
    doc.argv = ("git", "diff", "--numstat")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts == {"files": 1, "insertions": 3, "deletions": 2}


def test_name_status_blank_and_unknown_lines_skipped():
    doc = _doc("M\ta.py\n\nX\n")
    doc.argv = ("git", "diff", "--name-status")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 1


def test_status_long_renamed_copied_typechange():
    text = ("On branch main\nChanges to be committed:\n"
            "\trenamed:    old.py -> new.py\n"
            "\tcopied:     src.py -> dst.py\n"
            "\ttypechange: link.py\n")
    doc = _doc(text)
    doc.argv = ("git", "status")
    _answers.build("change_set", doc, "git/status")
    assert "renamed old.py -> new.py" in doc.items
    assert "copied src.py -> dst.py" in doc.items
    assert "retyped link.py" in doc.items
    assert doc.answer_counts["modified"] == 2
    assert doc.answer_counts["added"] == 1


def test_status_v2_short_and_space_code_skipped():
    doc = _doc("# branch.head main\n1 .M short\n")
    doc.argv = ("git", "status", "--porcelain=v2", "-b")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["modified"] == 0

    doc = _doc("   a.py\n")
    doc.argv = ("git", "status")
    _answers.build("change_set", doc, "git/status")
    assert doc.answer_counts["modified"] == 0


def test_diff_unterminated_quote_and_single_path_headers():
    text = ('diff --git "a/foo.py b/bar.py\n--- a/foo.py\n+++ b/bar.py\n'
            "@@ -1 +1 @@\n-a\n+b\n")
    doc = _doc(text)
    doc.argv = ("git", "diff")
    _answers.build("change_set", doc, "git/diff")
    # Незакрытая кавычка: путь теряется (битый вход), но подсчёт не падает.
    assert doc.answer_counts["modified"] == 0

    text = ("diff --git only.py\n--- a/only.py\n+++ b/only.py\n"
            "@@ -1 +1 @@\n-a\n+b\n")
    doc = _doc(text)
    doc.argv = ("git", "diff")
    _answers.build("change_set", doc, "git/diff")
    assert doc.answer_counts["modified"] == 1


def test_push_opaque_stderr_fallback():
    doc = _doc("", err="weird opaque message\n", exit=1, status="error")
    doc.argv = ("git", "push", "origin", "main")
    _answers.build("push_result", doc, "git/push")
    assert doc.verdict == "failed"
    assert doc.answer_counts["rejected"] == 0


def test_pytest_summary_lines_strict_parser():
    text = ("= 4 passed in 0.05s =\n"
            "1 failed in 0.1s\n"
            "1 error in 0.1s (0:00:01)\n"
            "= no tests ran =\n"
            "=== FAILURES ===\n"
            "= 2 passed, 1 warning in 0.2s =\n")
    assert _answers._pytest_summary_lines(text) == [
        "4 passed in 0.05s", "1 failed in 0.1s",
        "1 error in 0.1s (0:00:01)", "no tests ran",
        "2 passed, 1 warning in 0.2s"]


def test_pytest_single_bare_terminal_report_counts():
    doc = _doc("....\n4 passed in 0.05s\n")
    assert _answers.build("verdict_failures", doc, "test/pytest") is True
    assert doc.verdict == "ok"
    assert doc.answer_counts == {
        "passed": 4, "failed": 0, "skipped": 0, "errors": 0}


def test_pytest_multiple_terminal_reports_refused():
    doc = _doc("= 1 passed in 0.1s =\n= 0 passed in 0.1s =\n")
    assert _answers.build("verdict_failures", doc, "test/pytest") is False
    assert doc.verdict is None


def test_pytest_missing_terminal_report_without_failures_refused():
    doc = _doc("....\n")
    assert _answers.build("verdict_failures", doc, "test/pytest") is False
    assert doc.verdict is None


def test_pytest_missing_terminal_report_with_failure_header_fails():
    doc = _doc("____ test_x ____\nassert 0\n")
    assert _answers.build("verdict_failures", doc, "test/pytest") is True
    assert doc.verdict == "failed"
    assert doc.answer_counts["failed"] == 1


def test_pytest_missing_terminal_report_error_status_not_refused():
    doc = _doc("collecting ...\n", status="error")
    assert _answers.build("verdict_failures", doc, "test/pytest") is True
    assert doc.verdict == "failed"

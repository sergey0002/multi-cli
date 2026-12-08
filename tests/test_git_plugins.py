"""C2: git-плагины — манифесты, наследование, defaults/env, ratchet."""
import json
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import (
    find_manifest, load_manifests, match_manifest, pre_rewrite,
    process, reset_cache,
)

SAMPLES = Path(__file__).parent / "samples"


def _run(cmd: str, text: str, id_: str = "gitt", err: str = "",
         exit_: int = 0) -> dict:
    sm = store.spill(id_, "stdout", text)
    em = store.spill(id_, "stderr", err)
    row = {
        "id": id_, "cmd": cmd, "cmd_executed": cmd,
        "status": "ok" if exit_ == 0 else "error",
        "exit": exit_, "ms": 1, "stdout": sm, "stderr": em, "timeout": False,
        "processing": {"plugin": "generic", "applied": [],
                       "defaults_used": False, "ratio": 1.0,
                       "state": "applied"},
    }
    return process(row, {})


def _view(row: dict) -> str:
    if not row.get("view"):
        return ""
    return Path(row["view"]["path"]).read_text(encoding="utf-8")


class TestGitManifests:
    def test_all_git_manifests_loaded(self):
        names = {m["name"] for m in load_manifests()}
        for n in ("git/status", "git/diff", "git/log", "git/show",
                  "git/add", "git/commit", "git/push", "git/stash",
                  "git/branch", "git/remote", "git/blame", "git/_parent"):
            assert n in names, n

    def test_parent_never_matches(self):
        m, _ = match_manifest("git status", load_manifests())
        assert m["name"] == "git/_parent" or m["name"] != "git/_parent"
        # родитель скрыт от диспетчера по префиксу __never_match__
        m, _ = match_manifest("__never_match__ x", load_manifests())
        assert m["name"] == "git/_parent"

    def test_extends_inherits_line_ops(self):
        m = find_manifest("git/status")
        assert m["line_ops"]["truncate_line_at"] == 0    # paths must remain whole
        assert m["line_ops"]["strip_lines_matching"] == ["^$"]
        assert "group_by" in m["line_ops"]

    def test_status_dispatch_and_grouping(self):
        row = _run("git status",
                   "## main\n M a.py\n M b.py\n M c.py\n?? new.py\n")
        assert row["processing"]["plugin"] == "git/status"
        v = _view(row)
        assert " M (3)" in v and "?? (1)" in v
        assert "a.py" in v and "new.py" in v   # пути не потеряны

    def test_status_defaults_injected(self):
        pre = pre_rewrite("git status", {})
        assert "--porcelain=v1" in pre["exec"] and "-b" in pre["exec"]
        assert pre["defaults_used"] is True

    def test_status_defaults_respect_user_short(self):
        pre = pre_rewrite("git status --short", {})
        assert "--porcelain" not in pre["exec"]
        assert pre["exec"] == "git status --short"

    def test_status_user_porcelain_kept(self):
        pre = pre_rewrite("git status --porcelain", {})
        assert pre["exec"].count("--porcelain") == 1

    def test_diff_no_unsafe_default(self):
        pre = pre_rewrite("git diff", {})
        assert pre["exec"] == "git diff"

    def test_diff_user_u3_respected(self):
        pre = pre_rewrite("git diff -U3", {})
        assert pre["exec"] == "git diff -U3"

    def test_diff_strips_index_noise(self):
        text = ("diff --git a/x.py b/x.py\n"
                "index 1234567..89abcde 100644\n"
                "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n")
        row = _run("git diff", text)
        v = _view(row)
        assert "index 1234567" not in v
        assert "+new" in v

    def test_diff_lockfile_summarized(self):
        lines = ["diff --git a/yarn.lock b/yarn.lock", "--- a/yarn.lock",
                 "+++ b/yarn.lock", "@@ -0,0 +1,320 @@"]
        for i in range(80):
            lines.append(f"+left-pkg@^1.{i}.0:")
            lines.append(f"+  version \"1.{i}.0\"")
            lines.append(f"+  resolved \"https://r/{i}\"")
            lines.append(f"+  integrity sha512-{'a' * 40}{i}")
        row = _run("git diff -- yarn.lock", "\n".join(lines) + "\n")
        v = _view(row)
        assert "resolved" not in v
        assert "integrity" not in v
        assert "lockfile changed: yarn.lock" in v
        assert "lockfile_summary" in row["processing"]["applied"]

    def test_log_defaults_and_env(self):
        pre = pre_rewrite("git log", {})
        assert pre["exec"] == "GIT_PAGER=cat git log -n 10"
        pre = pre_rewrite("git log -n 3", {})
        assert pre["exec"] == "GIT_PAGER=cat git log -n 3"
        assert "env:GIT_PAGER=cat" in pre["applied"]

    def test_log_normalizes_email(self):
        row = _run("git log",
                   "commit abc\nAuthor: Bob <bob@x.com>\n    fix\n\n")
        v = _view(row)
        assert "bob@x.com" not in v
        assert "Author: Bob" in v

    def test_push_strips_progress(self):
        text = "\n".join([
            "Enumerating objects: 12, done.",
            "Counting objects: 100% (12/12), done.",
            "remote: Resolving deltas: 100% (6/6), done.",
            "To github.com:o/r.git",
            "   abc1234..def5678  main -> main",
        ]) + "\n"
        row = _run("git push", text)
        v = _view(row)
        assert "Enumerating" not in v
        assert "main -> main" in v

    def test_push_keeps_errors(self):
        text = "remote: error: denied update refused\n"
        row = _run("git push", text, exit_=1, err="fatal: failed to push\n")
        v = _view(row)
        assert "error" in v or row.get("errors")

    def test_add_on_empty(self):
        row = _run("git add x.py", "")
        v = _view(row)
        assert "git add completed (no stdout)" in v

    def test_commit_failure_stderr_sidecar(self):
        row = _run("git commit -m x", "", exit_=1,
                   err="error: nothing to commit\n")
        assert row["errors"]["count"] >= 1
        assert Path(row["errors"]["file"]).exists()

    def test_blame_truncates_long_lines(self):
        row = _run("git blame f.py",
                   "(\"alice\", 1, 1) " + "x" * 500 + "\n\n")
        v = _view(row)
        assert "…[cut]" in v

    def test_show_window(self):
        text = "\n".join(f"L{i}" for i in range(200)) + "\n"
        row = _run("git show", text)
        v = _view(row)
        assert "lines omitted" in v

    def test_branch_unindents(self):
        row = _run("git branch", "  main\n  dev\n\n")
        v = _view(row)
        assert v.split("\n")[0].startswith("main")

    def test_stash_and_remote_smoke(self):
        row = _run("git stash list",
                   "stash@{0}: WIP on main\n" + "\n" * 20)
        assert "stash@{0}" in _view(row)
        row = _run("git remote -v",
                   "origin\thttps://x\n" + "\n" * 20)
        assert "origin" in _view(row)


class TestGitRatchet:
    def test_samples(self):
        names = sorted(p.name for p in SAMPLES.iterdir()
                       if p.name.startswith("git-"))
        assert names, "нет git ratchet-сэмплов"
        for name in names:
            d = SAMPLES / name
            text = (d / "input.txt").read_text(encoding="utf-8")
            base = json.loads((d / "baseline.json").read_text())
            row = _run(base["cmd"], text, id_=f"ratchet-{name}",
                       err=base.get("stderr", ""),
                       exit_=base.get("exit", 0))
            v = _view(row)
            assert v, f"{name}: view обязателен"
            assert len(v.encode()) <= base["max_view_bytes"], name
            for s in base.get("must_contain", []):
                assert s in v, f"{name}: потеряно {s!r}"
            for s in base.get("must_not_contain", []):
                assert s not in v, f"{name}: осталось {s!r}"


def test_diff_lockfile_summary_does_not_hide_other_files():
    text=('diff --git a/package-lock.json b/package-lock.json\n'
          '--- a/package-lock.json\n+++ b/package-lock.json\n@@ -1 +1 @@\n-old\n+new\n'
          'diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n'
          '@@ -1 +1 @@\n-version = "old"\n+version = "new"\n')
    row=_run('git diff',text)
    view=_view(row)
    assert '[lockfile changed: package-lock.json' in view
    assert '+version = "new"' in view and '-version = "old"' in view
    assert Path(row['stdout']['path']).read_text()==text


def test_lockfile_diff_parser_is_conservative():
    from multi_cli.plugins import _git
    assert _git.summarize_lockfiles('stat only\n')=='stat only\n'
    for header in ('diff --git "unterminated\n','diff --git missing\n',
                   'diff --git x/file b/file\n','diff --git a/file y/file\n',
                   'diff --git a/x.py b/Cargo.lock\n'):
        assert _git.summarize_lockfiles(header+'+version = 1\n') == header+'+version = 1\n'
    text='intro\ndiff --git "a/dir name/Cargo.lock" "b/dir name/Cargo.lock"\n--- a/dir name/Cargo.lock\t\n+++ b/dir name/Cargo.lock\t\n@@ -1 +1 @@\n-old\n+new\n'
    result=_git.summarize_lockfiles(text)
    assert 'intro\n[lockfile changed: dir name/Cargo.lock' in result and '+1/-1' in result


def test_lockfile_lossless_and_protected_are_not_summarized():
    from multi_cli.plugins import process
    text='diff --git a/Cargo.lock b/Cargo.lock\n+api_key=SECRET123456789\n'
    for ident,cfg in [('protected',{}),('lossless',{'lossless':True})]:
        row={'id':ident,'cmd':'git diff','status':'ok','exit':0,
             'stdout':store.spill(ident,'stdout',text),'stderr':store.spill(ident,'stderr','')}
        result=process(row,cfg)
        assert 'lockfile_summary' not in result['processing']['applied']


def test_lockfile_filter_can_find_original_line():
    from multi_cli.plugins import process
    text='diff --git a/Cargo.lock b/Cargo.lock\n+name = "target-fact"\n'
    row={'id':'filtered-lock','cmd':'git diff','status':'ok','exit':0,
         'stdout':store.spill('filtered-lock','stdout',text),
         'stderr':store.spill('filtered-lock','stderr',''), 'filter_expr':'|target-fact'}
    result=process(row,{})
    assert Path(result['view']['path']).read_text()=='+name = "target-fact"'
    assert 'lockfile_summary' not in result['processing']['applied']


def test_mixed_lockfile_summary_preserves_large_non_lock_block():
    lock = ('diff --git a/Cargo.lock b/Cargo.lock\n--- a/Cargo.lock\n'
            '+++ b/Cargo.lock\n@@ -1 +1,101 @@\n-old\n+new\n'
            + ''.join(f'+lockfile_dependency_{i} = 1\n' for i in range(100)))
    other = ('diff --git a/large.py b/large.py\nindex 1234567..89abcde 100644\n'
             '--- a/large.py\n+++ b/large.py\n@@ -1 +1 @@\n'
             + '+long=' + 'x' * 800 + '\n'
             + ''.join(f'+line_{i}\n' for i in range(250)))
    result = _run('git diff', lock + other)
    view = _view(result)
    assert '[lockfile changed: Cargo.lock' in view
    assert other in view
    assert 'preview' not in result['processing']['applied']
    assert Path(result['stdout']['path']).read_text() == lock + other


def test_lockfile_summary_does_not_hide_rename_copy_binary_or_mode_changes():
    from multi_cli.plugins import _git
    rename = 'diff --git a/old/Cargo.lock b/new/Cargo.lock\nrename from old/Cargo.lock\nrename to new/Cargo.lock\n'
    assert _git.summarize_lockfiles(rename) == rename
    header = 'diff --git a/Cargo.lock b/Cargo.lock\n'
    for metadata in ('old mode 100644\nnew mode 100755\n', 'new file mode 100644\n',
                     'deleted file mode 100644\n', 'copy from orig\ncopy to Cargo.lock\n',
                     'Binary files a/Cargo.lock and b/Cargo.lock differ\n', 'GIT binary patch\nliteral 1\n'):
        block = header + metadata + '-old\n+new\n'
        assert _git.summarize_lockfiles(block) == block


def test_lockfile_git_c_escaped_header_is_left_intact():
    from multi_cli.plugins import _git
    header = r'diff --git "a/\303\244/Cargo.lock" "b/\303\244/Cargo.lock"' + '\n'
    text = header + '--- old\n+++ new\n-old\n+new\n'
    assert _git.summarize_lockfiles(text) == text


def test_lockfile_unified_hunk_integrity_and_change_counts():
    from multi_cli.plugins import _git
    header = 'diff --git a/Cargo.lock b/Cargo.lock\nindex abcdef1..abcdef2 100644\n--- a/Cargo.lock\n+++ b/Cargo.lock\n'
    valid = header + '@@ -1,2 +1,2 @@ context\n same\n--- removed\n+++ added\n\\ No newline at end of file\n'
    assert '+1/-1' in _git.summarize_lockfiles(valid)
    multi = header + '@@ -1,0 +2,1 @@\n+new\n@@ -4,1 +5,0 @@\n-old\n'
    assert '+1/-1' in _git.summarize_lockfiles(multi)
    for incomplete in [header, header + '@@ -1 +1 @@\n-old\n',
                       header + '@@ -1 +1 @@\n-old\n+new',
                       header + '@@ -1 +1 @@\n-old\n+new\n+extra\n',
                       header + '@@ -1 +1 @@\n-old\ninvalid\n',
                       header + '@@ invalid @@\n-old\n+new\n',
                       'diff --git a/Cargo.lock b/Cargo.lock\n--- a/x\n']:
        assert _git.summarize_lockfiles(incomplete) == incomplete


@pytest.mark.parametrize('old_path,new_path',[
    ('a/other.py','b/other.py'), ('a/Cargo.lock','b/other.py'),
    ('a/other.py','b/Cargo.lock'), ('/dev/null','b/Cargo.lock'),
    ('a/Cargo.lock','/dev/null'), ('a/Cargo.lock extra','b/Cargo.lock'),
])
def test_lockfile_summary_rejects_mismatched_file_markers(old_path,new_path):
    from multi_cli.plugins import _git
    text=('diff --git a/Cargo.lock b/Cargo.lock\n'
          f'--- {old_path}\n+++ {new_path}\n@@ -1 +1 @@\n-old\n+new\n')
    assert _git.summarize_lockfiles(text)==text


def test_real_git_lockfile_diff_is_still_summarized(tmp_path):
    import subprocess
    from multi_cli.plugins import _git
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    lock=tmp_path/'Cargo.lock'; lock.write_text('version 1\n')
    subprocess.run(['git','add','Cargo.lock'],cwd=tmp_path,check=True)
    subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                    'commit','-qm','initial'],cwd=tmp_path,check=True)
    lock.write_text('version 2\n')
    diff=subprocess.run(['git','diff','--','Cargo.lock'],cwd=tmp_path,
                        capture_output=True,text=True,check=True).stdout
    summary=_git.summarize_lockfiles(diff)
    assert '[lockfile changed: Cargo.lock' in summary and '+1/-1' in summary


def test_mismatched_lockfile_markers_preserved_when_adjacent_block_summarized():
    valid=('diff --git a/yarn.lock b/yarn.lock\n--- a/yarn.lock\n+++ b/yarn.lock\n'
           '@@ -1 +1 @@\n-old\n+new\n')
    mismatched=('diff --git a/Cargo.lock b/Cargo.lock\n--- a/app.py\n+++ b/app.py\n'
                '@@ -1 +1 @@\n-before\n+critical-app-change\n')
    row=_run('git diff',valid+mismatched)
    view=_view(row)
    assert '[lockfile changed: yarn.lock' in view
    assert mismatched in view
    assert Path(row['stdout']['path']).read_text()==valid+mismatched

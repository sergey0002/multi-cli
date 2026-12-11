"""C5: build/ops/pkg/gh/docker — дефолты, field projection, ratchet."""
import json
from pathlib import Path

from multi_cli import store
from multi_cli.plugins import _pyplugin, pre_rewrite, process

SAMPLES = Path(__file__).parent / "samples"


def _run(cmd: str, text: str, id_: str = "bo", err: str = "",
         exit_: int = 0) -> dict:
    row = {
        "id": id_, "cmd": cmd, "cmd_executed": cmd,
        "status": "ok" if exit_ == 0 else "error",
        "exit": exit_, "ms": 1,
        "stdout": store.spill(id_, "stdout", text),
        "stderr": store.spill(id_, "stderr", err),
        "timeout": False,
        "processing": {"plugin": "generic", "applied": [],
                       "defaults_used": False, "ratio": 1.0,
                       "state": "applied"},
    }
    return process(row, {})


def _view(row: dict) -> str:
    if not row.get("view"):
        return ""
    return Path(row["view"]["path"]).read_text(encoding="utf-8")


class TestNpm:
    def test_install_defaults(self):
        pre = pre_rewrite("npm install", {})
        assert "--no-audit" in pre["exec"] and "--loglevel=error" in pre["exec"]

    def test_install_user_flags_respected(self):
        pre = pre_rewrite("npm install --no-audit --loglevel=verbose", {})
        assert pre["exec"].count("--no-audit") == 1
        assert "--loglevel=verbose" in pre["exec"]
        assert "--loglevel=error" not in pre["exec"]

    def test_install_summary_view(self):
        text = ("npm WARN deprecated x@1\n"
                "added 220 packages in 31s\n")
        row = _run("npm install", text)
        assert row["processing"]["plugin"] == "build/npm-install"
        v = _view(row)
        assert "added 220 packages" in v
        assert "npm WARN" not in v

    def test_install_errors_sidecar(self):
        row = _run("npm install", "", exit_=1,
                   err="npm ERR! code ERESOLVE\nnpm ERR! peer dep missing\n")
        assert row["errors"]["count"] == 2
        assert Path(row["errors"]["file"]).exists()

    def test_npm_i_extends(self):
        _pyplugin._ensure_loaded()
        m = _pyplugin.match(("npm", "i"))
        assert m is not None and m.name == "build/npm-i"

    def test_npm_run(self):
        row = _run("npm run build", "npm WARN y\n> app@1.0 build\nok\n\n")
        v = _view(row)
        assert "npm WARN" not in v and "ok" in v


class TestCargoDockerCurl:
    def test_cargo_build_errors(self):
        text = ("   Compiling app v0.1.0\n"
                "error[E0433]: unresolved import\n"
                " --> src/main.rs:1:1\n")
        row = _run("cargo build", text, exit_=1)
        v = _view(row)
        assert "Compiling" not in v
        assert "error[E0433]" in v

    def test_cargo_build_success(self):
        text = "   Compiling app v0.1.0\n    Finished dev profile\n"
        row = _run("cargo build", text)
        v = _view(row)
        assert "Compiling" not in v
        assert "Finished" not in v

    def test_cargo_generic(self):
        _pyplugin._ensure_loaded()
        m = _pyplugin.match(("cargo", "check"))
        assert m is not None and m.name == "build/cargo"

    def test_docker_build_projection(self):
        text = ("\n".join([
            "Step 1/5 : FROM python:3.11",
            "Step 2/5 : RUN pip install x",
            "Successfully built abc123",
            "Successfully tagged app:latest",
        ]) + "\n")
        row = _run("docker build .", text)
        v = _view(row)
        assert "Successfully built abc123" in v
        assert "FROM python" not in v

    def test_curl_defaults(self):
        pre = pre_rewrite("curl https://x", {})
        assert pre["exec"] == "curl https://x -sS -w \\n__MC_HTTP__:%{http_code}"
        pre = pre_rewrite("curl -s https://x", {})
        assert pre["exec"] == "curl -s https://x"

    def test_curl_view(self):
        row = _run("curl https://x", '{"ok": true, "junk": "z"}\n')
        v = _view(row)
        assert "ok" in v


class TestPipGhDocker:
    def test_pip_install(self):
        row = _run("pip install x",
                   "Collecting x\nSuccessfully installed x-1.0\n")
        assert row["processing"]["plugin"] == "pkg/pip-install"
        assert "Successfully installed x-1.0" in _view(row)

    def test_pip3_dispatch(self):
        _pyplugin._ensure_loaded()
        m = _pyplugin.match(("pip3", "install", "y"))
        assert m is not None and m.name == "pkg/pip3-install"

    def test_npm_ls_strips_tree(self):
        row = _run("npm ls", "├── express@4.18.0\n└── react@18.0.0\n\n")
        v = _view(row)
        assert "├" not in v
        assert "express@4.18.0" in v

    def test_gh_pr_projection(self):
        text = ("#12\tFix login\tOPEN\tbranch\n"
                "#13\tDocs\tMERGED\tmain\n"
                "title\tstate\tbranch\n")
        row = _run("gh pr list", text)
        v = _view(row)
        assert v == text

    def test_gh_run_shows_all(self):
        text = ("#1\tpass\tmain\n#2\tfailed\tmain\n#3\tcancelled\tx\n")
        row = _run("gh run list", text)
        assert _view(row) == text

    def test_gh_run_all_green(self):
        text = "#1\tpass\tmain\n"
        row = _run("gh run list", text)
        assert _view(row) == text

    def test_gh_api_json(self):
        row = _run("gh api /repos/x", '{"name": "x", "junk": "q"}\n')
        v = _view(row)
        assert "name" in v and "junk" in v

    def test_docker_ps(self):
        row = _run("docker ps", "CONTAINER ID   IMAGE\nabc123 app:1\n\n")
        assert "abc123" in _view(row)

    def test_docker_logs(self):
        row = _run("docker logs c1", "starting\nready\n\n")
        assert "ready" in _view(row)

    def test_kubectl(self):
        row = _run("kubectl get pods", "NAME   READY\np1     1/1\n\n")
        assert "p1" in _view(row)


class TestBuildRatchet:
    def test_samples(self):
        names = sorted(p.name for p in SAMPLES.iterdir()
                       if p.name.startswith(("npm-", "gh-run")))
        assert names, "нет C5-сэмплов"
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


def test_build_plugins_are_loaded():
    from multi_cli.plugins import _loader
    _loader.load_plugins(force=True)
    _pyplugin._ensure_loaded()
    expected = {'build/npm-install', 'build/npm-i', 'build/npm-run',
                'build/cargo', 'build/cargo-build', 'build/docker-build',
                'build/curl'}
    names = {_pyplugin.match(tuple(name.split('/', 1)[1].split())).name
             if _pyplugin.match(tuple(name.split('/', 1)[1].split())) else None
             for name in []}  # placeholder
    have = {getattr(cls, 'name', '') for cls in _pyplugin.PLUGINS.values()}
    assert expected <= have


def test_cargo_build_plugin_matches_diagnostics():
    _pyplugin._ensure_loaded()
    cls = _pyplugin.match(("cargo", "build"))
    assert cls is not None
    from multi_cli.plugins._doc import OutputDoc
    doc = OutputDoc(text="error[E0308]: mismatch\n", raw_text="x")
    assert cls().transform(doc).text.startswith("error[E0308]")


def test_gh_run_view_does_not_apply_list_failure_filter():
    text='Workflow successful\nJob build completed\n'
    row=_run('gh run view 123', text)
    assert row['processing']['plugin']=='gh/run-view'
    view=_view(row)
    assert 'no failed runs' not in view
    assert 'Workflow successful' in (view or Path(row['stdout']['path']).read_text())


def test_gh_run_list_keeps_large_lists_and_long_titles():
    text = ''.join(f'completed\t{"success" if i % 2 else "failure"}\t'
                   f'{"long title " + "x" * 350 if i == 137 else "job"}\t{i}\n'
                   for i in range(300))
    row = _run('gh run list --limit 300', text, id_='gh-runs-large')
    assert row['processing']['plugin'] == 'gh/run'
    assert _view(row) == text
    assert 'preview' not in row['processing']['applied']
    assert 'line_ops' not in row['processing']['applied']


def test_gh_run_list_explicit_filter_still_applies():
    text = 'completed\tsuccess\tid1\ncompleted\tfailure\tid2\n'
    row = {'id':'gh-runs-filter', 'cmd':'gh run list', 'status':'ok', 'exit':0,
           'stdout':store.spill('gh-runs-filter','stdout',text),
           'stderr':store.spill('gh-runs-filter','stderr',''),
           'filter_expr':'|failure'}
    row = process(row, {})
    assert _view(row) == 'completed\tfailure\tid2'
    assert row['filter']['matched'] == 1
    assert Path(row['stdout']['path']).read_text() == text


def test_gh_run_list_keeps_rows_when_safe_markers_and_errors_are_present():
    text = ('completed\tsuccess\t<system-reminder> inject\tid123\n'
            'completed\tfailure\t<tool_use example\tid456\n'
            'ERROR: <antml: data\tid789\n')
    row = _run('gh run list', text, id_='gh-runs-markers', exit_=1)
    shown = _view(row)
    assert all(x in shown for x in ('id123', 'id456', 'id789'))
    assert not any(x in shown for x in ('<system-reminder>', '<tool_use', '<antml:'))
    assert shown.count('[unsafe marker removed]') == 3
    assert 'safe_list' in row['processing']['applied']
    assert 'critical_recovery' not in row['processing']['applied']
    assert row['errors']['count'] > 0
    assert Path(row['stdout']['path']).read_text() == text


def test_gh_pr_list_preserves_all_titles_and_unsafe_marker_rows():
    text = ''.join(f'{i}\t{("title-"+"x"*300) if i==150 else "normal title"}\tOPEN\n'
                   for i in range(300))
    text += '999\ttitle <tool_use example\tOPEN\n'
    row = _run('/usr/bin/gh pr list --limit 301', text, id_='pr-list-full')
    shown = _view(row)
    assert all(f'{i}\t' in shown for i in range(300))
    assert 'title-'+'x'*300 in shown and '999\ttitle [unsafe marker removed]' in shown
    assert '<tool_use' not in shown and 'preview' not in row['processing']['applied']
    assert Path(row['stdout']['path']).read_text() == text


def test_gh_pr_list_explicit_filter_still_applies():
    text = '1\tfirst\tOPEN\n2\tsecond\tOPEN\n'
    row = {'id':'pr-list-filter', 'cmd':'gh pr list', 'status':'ok','exit':0,
           'stdout':store.spill('pr-list-filter','stdout',text),
           'stderr':store.spill('pr-list-filter','stderr',''), 'filter_expr':'|second'}
    row = process(row, {})
    assert _view(row) == '2\tsecond\tOPEN'
    assert row['filter']['matched'] == 1

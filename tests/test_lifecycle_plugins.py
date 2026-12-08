"""C4: плагины tests/lint — state_machine, группировки, ratchet."""
import json
from pathlib import Path

from multi_cli import store
from multi_cli.plugins import match_manifest, pre_rewrite, process

SAMPLES = Path(__file__).parent / "samples"


def _run(cmd: str, text: str, id_: str = "lt", err: str = "",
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


class TestPytest:
    def test_failures_section(self):
        text = ("....F..\n\n=== FAILURES ===\n"
                "____ test_calc ____\n    assert total == 3\n"
                "\n= 1 failed, 3 passed in 0.12s =\n")
        row = _run("pytest", text, exit_=1)
        assert row["processing"]["plugin"] == "test/pytest"
        v = _view(row)
        assert "=== FAILURES ===" in v
        assert "assert total == 3" in v
        assert "1 failed" in v
        assert "....F.." not in v          # точечный прогресс вычищен

    def test_green_summary_only(self):
        text = "....\n\n= 4 passed in 0.05s =\n"
        row = _run("pytest", text)
        v = _view(row)
        assert "4 passed" in v
        assert "FAILURES" not in v

    def test_collection_error_falls_to_base(self):
        text = "ERROR file_not_found.py\n= no tests ran =\n"
        row = _run("pytest", text, exit_=2)
        v = _view(row)
        assert "ERROR file_not_found.py" in v

    def test_module_invocation(self):
        m, _ = match_manifest("python3 -m pytest -q", __import__(
            "multi_cli.plugins", fromlist=["load"]).load_manifests())
        assert m["name"] == "test/pytest-module"
        pre = pre_rewrite("python3 -m pytest -q", {})
        assert pre["exec"] == "python3 -m pytest -q"

    def test_hint_ok_says_nothing_to_read(self):
        row = _run("pytest", "....\n\n= 4 passed in 0.05s =\n")
        assert "do NOT read" in row.get("hint", "")

    def test_hint_mentions_rerun_on_failure(self):
        row = _run("pytest", "....F\n\n= 1 failed in 0.05s =\n", exit_=1)
        assert "pytest -k" in row.get("hint", "")

    def test_hint_ok_suppressed_when_output_reports_failures(self):
        # exit 0 (например, пайп в tail) не означает зелёный прогон
        row = _run("pytest", "FAILED tests/test_x.py::test_y\n= 1 failed =\n")
        assert "do NOT read" not in row.get("hint", "")


class TestGoJestCargo:
    def test_go_test_ok_lines(self):
        text = ("ok  \texample/pkg 0.5s\n"
                "?   \texample/new  [no test files]\n"
                "FAIL\n")
        row = _run("go test ./...", text, exit_=1)
        v = _view(row)
        assert "example/pkg" in v
        assert "FAIL" in v

    def test_go_fail_section(self):
        text = ("--- FAIL: TestX (0.00s)\n"
                "    x_test.go:10: boom\nFAIL\n")
        row = _run("go test", text, exit_=1)
        v = _view(row)
        assert "boom" in v

    def test_jest_fail(self):
        text = ("PASS src/a.test.js\n"
                "FAIL src/b.test.js\n"
                "  ● renders\n"
                "\nTests: 1 failed, 2 passed\n")
        row = _run("jest", text, exit_=1)
        v = _view(row)
        assert "FAIL src/b.test.js" in v
        assert "PASS" not in v
        assert "1 failed" in v

    def test_jest_npx_dispatch(self):
        m, _ = match_manifest("npx jest --watch", __import__(
            "multi_cli.plugins", fromlist=["load"]).load_manifests())
        assert m["name"] == "test/jest-npx"

    def test_cargo_test_noise_stripped(self):
        text = ("   Compiling demo v0.1.0\n"
                "    Finished test profile\n"
                "     Running unittests\n"
                "test tests::it_works ... ok\n"
                "\ntest result: ok. 1 passed\n")
        row = _run("cargo test", text)
        v = _view(row)
        assert "Compiling" not in v
        assert "it_works" in v

    def test_cargo_failures(self):
        text = ("test tests::bad ... FAILED\n"
                "\nfailures:\n\n---- tests::bad stdout ----\n"
                "thread panicked\n")
        row = _run("cargo test", text, exit_=1)
        v = _view(row)
        assert "thread panicked" in v


class TestLint:
    def test_ruff_groups(self):
        text = ("a.py:1:1: F401 unused import\n"
                "a.py:9:80: E501 line too long\n"
                "b.py:3:1: F841 unused var\n")
        row = _run("ruff check .", text, exit_=1)
        assert row["processing"]["plugin"] == "lint/ruff"
        v = _view(row)
        assert "a.py (2)" in v and "b.py (1)" in v
        assert "ruff check --fix" in row.get("hint", "")

    def test_eslint_groups(self):
        text = ("src/app.js\n"
                "  3:1  error  x is defined  no-unused-vars\n"
                "src/util.ts\n"
                "  1:1  warning  y  no-console\n")
        row = _run("eslint src/", text, exit_=1)
        v = _view(row)
        assert "src/app.js (1)" in v

    def test_tsc_groups(self):
        text = ("src/main.ts(10,5): error TS2345: bad arg\n"
                "src/util.ts(2,1): error TS1005: expected\n")
        row = _run("tsc --noEmit", text, exit_=2)
        v = _view(row)
        assert "src/main.ts (1)" in v and "src/util.ts (1)" in v

    def test_mypy_groups(self):
        text = ("app.py:4: error: Incompatible types\n"
                "app.py:9: error: Missing return\n")
        row = _run("mypy app/", text, exit_=1)
        v = _view(row)
        assert "app.py (2)" in v

    def test_clippy_extends_ruff(self):
        m, _ = match_manifest("cargo clippy", __import__(
            "multi_cli.plugins", fromlist=["load"]).load_manifests())
        assert m["name"] == "lint/clippy"
        assert "group_by" in m["line_ops"]      # унаследовано от ruff

    def test_prettier(self):
        text = ("Checking formatting...\n"
                "src/a.js\nsrc/b.js\nCode style issues found\n")
        row = _run("prettier --check .", text, exit_=1)
        v = _view(row)
        assert "Checking formatting" not in v
        assert "src/a.js" in v


class TestLifecycleRatchet:
    def test_samples(self):
        names = sorted(p.name for p in SAMPLES.iterdir()
                       if p.name.startswith(("pytest-", "ruff-")))
        assert names, "нет C4-сэмплов"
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

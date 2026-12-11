"""План 26: юнит-покрытие новых плагинов и wrapper-aware dispatch."""
import sys

import pytest

from multi_cli.plugins import _dispatch, _pyplugin

@pytest.fixture(autouse=True)
def _plugins():
    """Другие тесты вызывают reset(): загружаем реестр перед каждым кейсом."""
    _pyplugin._ensure_loaded()
    yield


def _mod(name):
    """Модуль плагина по имени (загрузчик регистрирует синтетические имена)."""
    return sys.modules[_pyplugin.PLUGINS[name].__module__]
from multi_cli.plugins._doc import OutputDoc
from multi_cli.plugins._script_base import error_lines, script_digest


def _doc(argv, text="", err="", code=0, stdout_path=""):
    return OutputDoc(command=" ".join(argv), argv=argv, text=text,
                     stderr_text=err, exit_code=code,
                     settings={"stdout_path": stdout_path})


# --- _dispatch.unwrap_wrappers (T00.2) ------------------------------------

@pytest.mark.parametrize("cmd,expected,applied", [
    ("cd /srv && python3 x.py", ["python3", "x.py"], ["cd"]),
    ("cd /srv ; python3 x.py", ["python3", "x.py"], ["cd"]),
    ("env A=1 B=2 pytest -q", ["pytest", "-q"], ["env"]),
    ("timeout 30 pytest", ["pytest"], ["timeout"]),
    ("nohup python3 x.py", ["python3", "x.py"], ["nohup"]),
    ("exec python3 x.py", ["python3", "x.py"], ["exec"]),
    ("nice -n 10 python3 x.py", ["python3", "x.py"], ["nice"]),
    ("nice python3 x.py", ["python3", "x.py"], ["nice"]),
    ("bash -c 'pytest -q'", ["pytest", "-q"], ["shell"]),
    ("sh -lc 'ruff check .'", ["ruff", "check", "."], ["shell"]),
    ("pytest -q || true", ["pytest", "-q"], []),
    ("pytest -q | tail -5", ["pytest", "-q"], []),
    ("pytest -q", ["pytest", "-q"], []),
    ("", [], []),
])
def test_unwrap_wrappers(cmd, expected, applied):
    argv, applied_wrappers = _dispatch.unwrap_wrappers(
        _dispatch.normalize_tokens(_dispatch.tokenize(cmd)))
    assert argv == expected
    assert applied_wrappers == applied


def test_unwrap_wrappers_strips_path_prefix_and_nested():
    argv, applied = _dispatch.unwrap_wrappers(
        ["/usr/bin/env", "A=1", "cd", "/x", "&&", "python3", "y.py"])
    assert argv == ["python3", "y.py"]
    assert applied == ["env", "cd"]


def test_unwrap_wrappers_ignores_env_without_assignments():
    argv, applied = _dispatch.unwrap_wrappers(["env", "pytest"])
    assert argv == ["env", "pytest"] and applied == []


def test_unwrap_wrappers_ignores_cd_without_operator():
    argv, applied = _dispatch.unwrap_wrappers(["cd", "/x"])
    assert argv == ["cd", "/x"] and applied == []


def test_unwrap_wrappers_short_timeout_is_kept():
    argv, applied = _dispatch.unwrap_wrappers(["timeout"])
    assert argv == ["timeout"] and applied == []


# --- _script_base (T01–T04) ----------------------------------------------

def test_error_lines_unified_with_builder():
    text = "".join(f"error {i}\n" for i in range(30))
    lines = error_lines(text)
    assert len(lines) == 30 and lines[0] == "error 0"


def test_script_digest_reports_lines_and_errors():
    doc = _doc(["bash", "x.sh"], "ok\nboom error\n", code=0)
    digest = script_digest(doc)
    assert digest.startswith("lines: 2 errors: 1\n")


# --- script/* -------------------------------------------------------------

def test_python_file_refuses_flags_and_module():
    assert _mod("script/python-file").error_lines(
        "".join(f"error {i}\n" for i in range(25)))[:1] == ["error 0"]
    doc = _doc(["python3", "--version"], "Python 3.11\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["script/python-file"], {}).transform(doc)
    assert out.kind == "refuse"


def test_bash_file_refuses_non_script():
    doc = _doc(["bash", "-c", "echo x"], "x\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["script/bash-file"], {}).transform(doc)
    assert out.kind == "refuse"


def test_pwsh_file_requires_file_flag():
    doc = _doc(["pwsh", "-Command", "x"], "x\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["script/pwsh-file"], {}).transform(doc)
    assert out.kind == "refuse"


# --- docker/exec (T07) ----------------------------------------------------

def test_docker_exec_container_defaults_to_empty():
    _container = _mod("docker/exec")._container
    assert _container(["docker", "exec", "-it"]) == ""
    assert _container(["docker", "exec"]) == ""


def test_docker_exec_extra_stderr_is_appended_once():
    doc = _doc(["docker", "exec", "c", "ls"], "", err="error: nope\n", code=1)
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["docker/exec"], {}).transform(doc)
    assert out.text.count("error: nope") == 1
    assert out.verdict == "failed"


def test_docker_exec_where_refs_on_truncation():
    text = "".join(f"line {i}\n" for i in range(200))
    doc = _doc(["docker", "exec", "c", "ls"], text, stdout_path="/tmp/out")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["docker/exec"], {}).transform(doc)
    assert out.provenance.get("content_delivery") is True
    assert "exit=0" in out.text


# --- docker/compose (T11) -------------------------------------------------

def test_compose_ignores_header_and_short_lines():
    _parse = _mod("docker/compose")._parse
    states = _parse("NAME IMAGE COMMAND SERVICE CREATED STATUS PORTS\n"
                    "Container app-1  Running\nx\n")
    assert states == {"app-1": "Running"}


def test_compose_empty_output_is_explicit_answer():
    doc = _doc(["docker", "compose", "ps"], "", code=0)
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["docker/compose"], {}).transform(doc)
    assert out.verdict == "empty"
    assert out.answer_counts == {"services": 0, "started": 0, "failed": 0}


# --- sys/ps (T10) ---------------------------------------------------------

def test_ps_parse_handles_short_and_uncolumned_rows():
    _parse = _mod("sys/ps")._parse
    assert _parse("PID %CPU %MEM\n1 0.5\n") == [
        {"pid": "1", "cpu": 0.5, "mem": None, "cmd": "1 0.5"}]
    assert _parse("COMMAND\nonly-command\n") == [
        {"pid": "", "cpu": None, "mem": None, "cmd": "only-command"}]


def test_ps_parse_skips_non_numeric_cpu():
    _parse = _mod("sys/ps")._parse
    rows = _parse("PID %CPU %MEM\n1 abc 0.1\n2 1.0 0.2\n")
    assert [row["pid"] for row in rows] == ["2"]


# --- sys/wc (T08) ---------------------------------------------------------

def test_wc_parse_full_and_single_column():
    _parse = _mod("sys/wc")._parse
    assert _parse("10 20 30 a.txt\n") == [("a.txt", 10, 20, 30)]
    assert _parse("42\n") == [("", 42, 0, 0)]


# --- search/ls (T23) ------------------------------------------------------

def test_ls_long_listing_delegates_to_ls_la():
    doc = _doc(["ls", "-l"],
               "total 4\n-rw-r--r-- 1 u g 12 Dec 10 10:00 a.py\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["search/ls"], {}).transform(doc)
    assert out.answer_counts and out.answer_counts["entries"] == 1


def test_ls_without_long_listing_keeps_digest():
    doc = _doc(["ls"], "a.py\nb.py\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["search/ls"], {}).transform(doc)
    assert out.verdict is None and out.text == "a.py\nb.py\n"


def test_ls_long_listing_without_ls_la_plugin(monkeypatch):
    doc = _doc(["ls", "-l"], "a.py\n")
    monkeypatch.setitem(_pyplugin.PLUGINS, "search/ls-la", None)
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["search/ls"], {}).transform(doc)
    assert out.text == "a.py\n"


# --- добивки покрытия веток ----------------------------------------------

def test_php_refuses_flags():
    doc = _doc(["php", "--version"], "PHP 8.3\n")
    out = _pyplugin._instantiate(_pyplugin.PLUGINS["php"], {}).transform(doc)
    assert out.kind == "refuse"


def test_sed_chained_ranges_produce_window_blocks():
    doc = _doc(["sed", "-n", "1,10p;20,30p"], "a\nb\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["read/sed"], {}).transform(doc)
    assert "window 1: 1-10 window 2: 20-30" in out.text


def test_sed_failure_keeps_digest_untouched():
    doc = _doc(["sed", "-n", "1,2p", "missing"], "", code=2)
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["read/sed"], {}).transform(doc)
    assert out.text == "" and "window" not in out.provenance.get("markers", [])


def test_docker_exec_error_with_truncated_output_adds_where():
    text = "".join(f"line {i}\n" for i in range(150))
    doc = _doc(["docker", "exec", "c", "ls"], text,
               err="error: boom\n", code=1, stdout_path="/tmp/out")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["docker/exec"], {}).transform(doc)
    assert out.verdict == "failed"
    assert out.where_refs and out.where_refs.get("stdout") == "/tmp/out"


def test_ps_parse_skips_rows_shorter_than_command_column():
    _parse = _mod("sys/ps")._parse
    assert _parse("PID COMMAND\n1\n2 node\n") == [
        {"pid": "2", "cpu": None, "mem": None, "cmd": "node"}]


def test_wc_parse_ignores_three_column_line():
    _parse = _mod("sys/wc")._parse
    assert _parse("10 20 a.txt\n") == []


def test_first_token_of_empty_argv():
    assert _dispatch._first([]) == ""


def test_sed_without_ranges_reports_only_counts():
    doc = _doc(["sed", "s/a/b/"], "a\n")
    out = _pyplugin._instantiate(
        _pyplugin.PLUGINS["read/sed"], {}).transform(doc)
    assert out.text.startswith("lines: 1\neof: yes\n")


def test_engine_matches_plugin_through_wrappers(monkeypatch, tmp_path):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
    from multi_cli import store
    from multi_cli.plugins import process
    row = {"id": "unwrap1", "cmd": "cd /srv && pytest -q", "status": "error",
           "exit": 1,
           "stdout": store.spill("unwrap1", "stdout", "FAILED test_x\n"),
           "stderr": store.spill("unwrap1", "stderr", ""), "attrs": {}}
    out = process(row, {})
    assert out["processing"]["plugin"] == "test/pytest"
    assert "unwrap:cd" in out["processing"]["applied"]


# --- kilo replay: обёртки и усечение без ссылки --------------------------

def test_normalize_tokens_keeps_assignment_prefix():
    assert _dispatch.normalize_tokens(["P=/opt/x", "ls"]) == ["P=/opt/x", "ls"]
    assert _dispatch.normalize_tokens(["/usr/bin/git", "status"]) == [
        "git", "status"]


def test_unwrap_wrappers_strips_bare_assignment():
    argv, applied = _dispatch.unwrap_wrappers(_dispatch.normalize_tokens(
        _dispatch.tokenize('P=/opt/x/lib; ls "$P" | head -30')))
    assert argv[:2] == ["ls", "$P"] and applied == ["env"]


def test_generic_truncated_view_gets_path_hint(monkeypatch, tmp_path):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path))
    from multi_cli import store
    from multi_cli.plugins import process
    text = "".join(f"line {i} unique payload {i}\n" for i in range(500))
    row = {"id": "g1", "cmd": "mytool --run", "status": "ok", "exit": 0,
           "stdout": store.spill("g1", "stdout", text),
           "stderr": store.spill("g1", "stderr", ""), "attrs": {}}
    out = process(row, {})
    assert out.get("_view_truncated") is True
    assert out["stdout"]["path"] in out["hint"]


def test_view_truncated_flag_is_hidden_in_projection():
    from multi_cli import rowview
    assert "_view_truncated" in rowview.DEFAULT_DROP


def test_truncated_view_without_stdout_path_keeps_hint():
    from multi_cli.plugins import _engine
    row = {"_view_truncated": True, "hint": "окно", "stdout": {}}
    _engine._append_truncated_path(row)
    assert row["hint"] == "окно"


def test_ps_parse_no_header_variants():
    _parse = _mod("sys/ps")._parse
    rows = _parse("user 123 4.5 1.0 0 0 ? Ss Jan01 0:00 node\n")
    assert rows == [{"pid": "123", "cpu": 4.5, "mem": 1.0, "cmd": "node"}]
    rows = _parse("123 node\n")
    assert rows == [{"pid": "123", "cpu": None, "mem": None, "cmd": "node"}]
    rows = _parse("PID %CPU\n123 4.5\n")
    assert rows == [{"pid": "123", "cpu": 4.5, "mem": None, "cmd": "123 4.5"}]
    rows = _parse("user 123 xyz 1.0 0 0 ? Ss Jan01 0:00 node\n")
    assert rows and rows[0]["pid"] == "user"


def test_wc_parse_spaces_flags_and_total():
    _parse = _mod("sys/wc")._parse
    assert _parse("  10  20 300 my file.txt\n") == [("my file.txt", 10, 20, 300)]
    assert _parse("500 a.txt\n", ("wc", "-c", "a.txt")) == [("a.txt", 0, 0, 500)]
    assert _parse("7 a.txt\n", ("wc", "-w", "a.txt")) == [("a.txt", 0, 7, 0)]
    assert _parse("42\n", ("wc", "-l")) == [("", 42, 0, 0)]
    assert _parse("42 total\n", ("wc", "-l", "--total=only")) == [("total", 42, 0, 0)]
    assert _parse("10 20 300 a.txt\n30 60 900 total\n") == [("a.txt", 10, 20, 300)]
    assert _parse("10 a.txt\n20 total\n") == []


def test_wc_parse_bare_number_words_bytes_and_blank():
    _parse = _mod("sys/wc")._parse
    assert _parse("\n42\n", ("wc", "-l")) == [("", 42, 0, 0)]
    assert _parse("42\n", ("wc", "-w")) == [("", 0, 42, 0)]
    assert _parse("500\n", ("wc", "-c")) == [("", 0, 0, 500)]


def test_sed_ranges_expression_forms():
    _ranges = _mod("read/sed")._ranges
    assert _ranges(["sed", "-n", "-e", "1,3p", "f.txt"]) == [("1", "3")]
    assert _ranges(["sed", "-n", "--expression=2p", "f.txt"]) == [("2", "2")]
    assert _ranges(["sed", "-n", "--expression", "$p", "f.txt"]) == [("$", "$")]
    assert _ranges(["sed", "-n"]) == []
    assert _ranges(["sed", "-n", "5p"]) == [("5", "5")]

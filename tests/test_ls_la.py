"""test_ls_la.py — плагин search/ls-la: разбор длинного листинга и ответ 6.17–6.26."""
import json
from pathlib import Path

from multi_cli.plugins import _pyplugin, process
from multi_cli.plugins._doc import OutputDoc
from multi_cli import store


def _plugin():
    """Класс плагина и его модуль (directory name с дефисом — импорт по файлу)."""
    import sys
    _pyplugin._ensure_loaded()
    cls = _pyplugin.PLUGINS["search/ls-la"]
    return sys.modules[cls.__module__], cls


def _doc(text="", err="", code=0, raw=None, path=""):
    doc = OutputDoc(command="ls -la", argv=("ls", "-la"), text=text,
                    raw_text=raw if raw is not None else text,
                    stderr_text=err, exit_code=code)
    if path:
        doc.settings["stdout_path"] = path
    return doc


def _entry(name, mode="-rw-r--r--", size=10, links=1):
    return f"{mode} {links} user group {size} Dec 10 12:00 {name}"


def test_parse_counts_all_entry_kinds_and_hidden():
    entries, blocks = _plugin()[0]._parse(
        "total 9\n"
        + _entry(".", "drwxr-xr-x", 128)
        + "\n" + _entry("..", "drwxr-xr-x", 4096)
        + "\n" + _entry("README.md", size=6)
        + "\n" + _entry("src", "drwxr-xr-x", 60)
        + "\n" + _entry("link", "lrwxrwxrwx", 3)
        + "\n" + _entry(".hidden", size=0)
        + "\n" + _entry("null", "crw-rw-r--", 0))
    assert blocks == 9
    assert [e["name"] for e in entries] == [
        "README.md", "src", "link", ".hidden", "null"]
    assert [e["kind"] for e in entries] == ["file", "dir", "link", "file", "other"]
    assert entries[3]["hidden"] is True


def test_parse_device_size_is_not_bytes():
    entries, _ = _plugin()[0]._parse(
        "total 8\n" + _entry("null", "crw-rw-r--", 0).replace(" 0 ", " 1, 3 "))
    assert entries[0]["size"] == 0


def test_parse_skips_unknown_lines():
    entries, blocks = _plugin()[0]._parse("garbage\n\ntotal 4\n")
    assert entries == [] and blocks == 4


def test_error_lines_dedup_and_cap():
    lines = "\n".join(f"ls: cannot open directory 'd{i}': No such file or directory"
                      for i in range(25))
    errors = _plugin()[0]._error_lines("ok line\n" + lines)
    assert len(errors) == 20
    assert len(set(errors)) == 20


def test_item_rendering():
    item = _plugin()[0]._item
    assert item({"name": "src", "kind": "dir"}) == "src/"
    assert item({"name": "a.py", "kind": "file", "size": 12}) == "a.py 12"
    assert item({"name": "l -> a.py", "kind": "link"}) == "l -> a.py"
    assert item({"name": "null", "kind": "other"}) == "null"


def test_transform_success_counts_and_digest():
    text = ("total 9\n" + _entry(".", "drwxr-xr-x", 128) + "\n"
            + _entry("README.md", size=6) + "\n"
            + _entry("src", "drwxr-xr-x", 60) + "\n"
            + _entry("link -> src", "lrwxrwxrwx", 3))
    doc = _plugin()[1]().transform(_doc(text))
    assert doc.verdict == "ok"
    assert doc.answer_counts == {
        "entries": 3, "dirs": 1, "files": 1, "links": 1, "hidden": 0,
        "bytes": 6, "blocks": 9}
    assert doc.text.splitlines() == [
        "entries=3 dirs=1 files=1 links=1 hidden=0 bytes=6 blocks=9",
        "README.md 6", "src/", "link -> src"]
    assert doc.where_refs is None


def test_transform_failure_reports_error_lines():
    doc = _plugin()[1]().transform(_doc(
        "", err="ls: cannot open directory 'x': No such file or directory\n", code=2,
        path="/spill/out"))
    assert doc.verdict == "failed"
    assert doc.answer_counts["entries"] == 0
    assert doc.items == ["ls: cannot open directory 'x': No such file or directory"]
    assert doc.where_refs == {"full": "/spill/out"}


def test_transform_failure_without_stderr_message():
    doc = _plugin()[1]().transform(_doc("partial", code=1))
    assert doc.verdict == "failed"
    assert doc.items == ["ls failed with exit code 1"]


def test_transform_empty_directory():
    doc = _plugin()[1]().transform(_doc("total 8\n" + _entry(".", "drwxr-xr-x") + "\n"
                                  + _entry("..", "drwxr-xr-x")))
    assert doc.verdict == "empty"
    assert doc.answer_counts["entries"] == 0
    assert doc.text.startswith("entries=0 ")


def test_transform_falls_back_to_plain_lines():
    doc = _plugin()[1]().transform(_doc("alpha\nbeta\n"))
    assert doc.verdict == "ok"
    assert doc.answer_counts["entries"] == 2
    assert doc.items == ["alpha", "beta"]


def test_transform_caps_long_listing():
    text = "total 8\n" + "\n".join(_entry(f"f{i:03}") for i in range(210))
    doc = _plugin()[1]().transform(_doc(text))
    assert doc.verdict == "ok"
    assert doc.answer_counts["entries"] == 210
    assert doc.items[-1] == "... 10 entries omitted ..."
    assert len(doc.items) == 201
    assert doc.text.splitlines()[-1] == "... 10 entries omitted ..."
    assert doc.where_refs is None


def test_transform_sets_where_for_large_source():
    text = "total 8\n" + _entry("a.py", size=1) + "\n" + "x" * 900
    doc = _plugin()[1]().transform(_doc(text, path="/spill/full"))
    assert doc.where_refs == {"full": "/spill/full"}


def test_transform_uses_raw_text_when_digest_is_empty():
    text = "total 8\n" + _entry("a.py") + "\n"
    doc = _plugin()[1]().transform(_doc("", raw=text))
    assert doc.answer_counts["entries"] == 1


def test_transform_strips_ansi():
    text = "\x1b[0m" + _entry("a.py") + "\x1b[0m\n"
    doc = _plugin()[1]().transform(_doc(text))
    assert doc.answer_counts["entries"] == 1
    assert doc.items == ["a.py 10"]


def test_dispatcher_prefers_long_listing_and_rejects_other_flags():
    _pyplugin._ensure_loaded()
    assert _pyplugin.match(("ls", "-la")).name == "search/ls-la"
    assert _pyplugin.match(("ls", "-la", "src")).name == "search/ls-la"
    assert _pyplugin.match(("ls", "-l")).name == "search/ls"
    assert _pyplugin.match(("ls", "-la", "--color")).name == "search/ls-la"


def test_end_to_end_process_publishes_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    text = ("total 40\n"
            + "\n".join(_entry(f"file{i}.py", size=100 + i) for i in range(6))
            + "\n" + _entry("src", "drwxr-xr-x", 60) + "\n")
    row = {"id": "e2e", "cmd": "ls -la", "status": "ok", "exit": 0,
           "stdout": store.spill("e2e", "stdout", text),
           "stderr": store.spill("e2e", "stderr", ""), "attrs": {}}
    out = process(row, {})
    assert out["processing"]["plugin"] == "search/ls-la"
    assert out["processing"]["verdict"] == "ok"
    view = Path(out["view"]["path"]).read_text()
    assert "entries=7" in view and "file0.py 100" in view


def test_golden_file_present_and_generated():
    path = Path(__file__).parent / "golden" / "manifests" / "search__ls-la.json"
    data = json.loads(path.read_text())
    assert data["manifest"] == "search/ls-la"
    assert len(data["cases"]) >= 2
    assert all(case.get("answers") == "inventory" for case in data["cases"])


def test_parse_human_sizes_iso_dates_and_multidir():
    _parse = _plugin()[0]._parse
    entries, _blocks = _parse(
        "-rw-r--r-- 1 user group 1.2K Dec 10 12:00 a.txt\n"
        "-rw-r--r-- 1 user group 4096 2024-01-02 12:00 b.txt\n")
    by_name = {e["name"]: e for e in entries}
    assert by_name["a.txt"]["size"] == int(1.2 * 1024)
    assert by_name["b.txt"]["size"] == 4096

    entries, blocks = _parse(
        "total 8\nd1:\n"
        "-rw-r--r-- 1 user group 10 Dec 10 12:00 a.py\n"
        "total 4\nd2:\n"
        "-rw-r--r-- 1 user group 20 Dec 10 12:00 a.py\n")
    assert [e["name"] for e in entries] == ["d1/a.py", "d2/a.py"]
    assert blocks == 12


def test_partial_listing_keeps_entries_and_error():
    _cls_mod, cls = _plugin()
    doc = _doc("-rw-r--r-- 1 user group 10 Dec 10 12:00 good.py\n",
               err="ls: cannot access bad: No such file or directory\n", code=2)
    out = cls().transform(doc)
    assert out.verdict == "failed"
    assert out.answer_counts["entries"] == 1
    assert any("cannot access" in it for it in out.items)


def test_parse_loose_fallback_and_bad_size():
    mod = _plugin()[0]
    assert mod._size_bytes("abc") == 0
    assert mod._size_bytes("1,024") == 0
    entries, _blocks = mod._parse(
        "-rw-r--r-- 1 user group abc 2024-01-02 12:00 weird.txt\n"
        "-rw-r--r-- 1 user group abc 2024-01-02 12:00 .\n")
    assert [e["name"] for e in entries] == ["weird.txt"]
    assert entries[0]["size"] == 0
    assert entries[0]["kind"] == "file"

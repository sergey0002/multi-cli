"""kilo_history_stats.py — агрегация команд истории Kilo по синтетической БД.

Покрытие: family_of/attrs_of, один проход по part, повторы, наборы атрибутов,
ошибки/пустые выводы, рендер Markdown и запись JSON.
"""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "kilo_history_stats", Path(__file__).resolve().parents[1] / "scripts/kilo_history_stats.py"
)
khs = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(khs)


def _part(command: str | None, output: str = "", status: str = "completed",
          tool: str = "bash") -> str:
    state = {"status": status, "input": {"command": command} if command is not None else {},
             "output": output}
    return json.dumps({"type": "tool", "tool": tool, "state": state})


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "kilo.db"
    con = sqlite3.connect(path)
    con.execute("create table session (id text primary key, directory text)")
    con.execute("create table part (id text primary key, session_id text, "
                "time_created integer, data text)")
    con.execute("insert into session values ('s1', '/home/u/projects/multicall')")
    con.execute("insert into session values ('s2', '/home/u/projects/other')")
    rows = [
        ("p1", "s1", 1000, _part("git status --short", "x" * 400)),
        ("p2", "s1", 1100, _part("git status --short", "x" * 400)),
        ("p3", "s1", 1200, _part("pytest -q", "y" * 800)),
        ("p4", "s1", 1300, _part("pytest -q --attr mode=ci", "z" * 1200, status="error")),
        ("p5", "s2", 1400, _part("ls -la", "")),
        ("p6", "s1", 1500, json.dumps({"type": "text", "text": "not a tool"})),
        ("p7", "s1", 1600, json.dumps({"type": "tool", "tool": "read",
                                       "state": {"input": {"filePath": "a.py"}}})),
        ("p8", "s1", 1700, _part("bash -c 'git log --oneline'", "q" * 200)),
        ("p9", "s1", 1800, _part("python3 -m pytest -x", "w" * 200)),
        ("p10", "s1", 1900, _part("git apply <<'EOF'\n--- a\n+++ b\nEOF", "n" * 500)),
        ("p11", "s1", 2000, _part("pytest --attr patch=abc123 --attr mode=ci --color",
                                  "m" * 200)),
    ]
    con.executemany("insert into part values (?, ?, ?, ?)", rows)
    con.commit()
    con.close()
    return path


def test_family_of_unwraps_and_groups():
    assert khs.family_of("git status --short") == "git status"
    assert khs.family_of("sudo FOO=1 npm test -- --watch") == "npm test"
    assert khs.family_of("bash -c 'pytest -q'") == "pytest"
    assert khs.family_of("bash ./multi-exec.sh --mode sequential") == "multi-exec.sh"
    assert khs.family_of("python3 -m pytest -x") == "python3 -m pytest"
    assert khs.family_of("python3 script.py") == "python3 script.py"
    assert khs.family_of("npx vitest run") == "npx vitest"
    assert khs.family_of("") == "<empty>"


def test_attrs_of_flags_and_attr_keys():
    assert khs.attrs_of("pytest -q --attr mode=ci --attr os=linux") == (
        "-q", "attr:mode", "attr:os",
    )
    assert khs.attrs_of("git status --short") == ("--short",)
    assert khs.attrs_of("ls") == ()


def test_attrs_of_filters_noise_values_and_flags():
    assert khs.attrs_of("pytest --attr patch=abc123 --attr mode=ci --color") == (
        "attr:mode",
    )
    assert khs.attrs_of("pytest --attr build=deadbeefdeadbeefdeadbeef") == ()
    assert khs.attrs_of("git status --short --no-color") == ("--short",)


def test_is_noise_command():
    assert khs.is_noise_command("git apply <<'EOF'\n--- a\n+++ b\nEOF")
    assert khs.is_noise_command("python3 -c 'print(1)'")
    assert khs.is_noise_command("sed -i 's/a/b/' file.py")
    assert not khs.is_noise_command("git status --short")
    assert not khs.is_noise_command("pytest -q")


def test_build_stats_aggregates(db: Path):
    con = khs.open_db(str(db))
    try:
        stats = khs.build_stats(khs.iter_calls(con))
    finally:
        con.close()
    fam = {r["family"]: r for r in stats["families"]}
    assert fam["git status"]["calls"] == 2
    assert fam["git status"]["unique_commands"] == 1
    assert fam["git status"]["unique_attr_sets"] == 1
    assert fam["pytest"]["calls"] == 3
    assert fam["pytest"]["errors"] == 1
    assert fam["pytest"]["p50"] == 200
    assert fam["pytest"]["unique_attr_sets"] == 3
    assert fam["ls"]["empty"] == 1
    assert stats["totals"]["calls"] == 8
    assert stats["totals"]["sessions"] == 2
    assert stats["totals"]["empty"] == 1
    assert stats["totals"]["noise_calls"] == 1
    assert stats["totals"]["raw_calls"] == 9
    assert stats["tools"]["bash"] == 8


def test_build_stats_repeats_and_signatures(db: Path):
    con = khs.open_db(str(db))
    try:
        stats = khs.build_stats(khs.iter_calls(con))
    finally:
        con.close()
    by_cmd = {r["command"]: r for r in stats["commands"]}
    assert by_cmd["git status --short"]["calls"] == 2
    assert by_cmd["git status --short"]["family"] == "git status"
    sig = {(r["family"], tuple(r["attrs"])): r for r in stats["signatures"]}
    assert sig[("pytest", ("-q",))]["calls"] == 1
    assert sig[("pytest", ("-q", "attr:mode"))]["errors"] == 1
    assert sig[("pytest", ("attr:mode",))]["calls"] == 1


def test_render_markdown_and_json(db: Path, tmp_path: Path, capsys: pytest.CaptureFixture):
    con = khs.open_db(str(db))
    try:
        stats = khs.build_stats(khs.iter_calls(con))
    finally:
        con.close()
    md = khs.render_markdown(stats, {"db": "x", "window": "w"})
    assert "## Топ семейств по токенам вывода" in md
    assert "`pytest`" in md

    out_json = tmp_path / "s.json"
    out_md = tmp_path / "s.md"
    rc = khs.main(["--db", str(db), "--json", str(out_json), "--md", str(out_md)])
    assert rc == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["totals"]["calls"] == 8
    assert data["totals"]["noise_calls"] == 1
    assert out_md.exists()
    assert "Статистика команд" in capsys.readouterr().out


def test_main_missing_db_exits(tmp_path: Path):
    with pytest.raises(SystemExit, match="не найден"):
        khs.main(["--db", str(tmp_path / "nope.db"), "--quiet"])


def test_redact_masks_common_secret_shapes():
    assert khs.redact("curl -H 'Authorization: Bearer abc123456789' api") == (
        "curl -H 'Authorization: Bearer <REDACTED>' api")
    assert khs.redact("deploy --token=abc123 --password hunter2") == (
        "deploy --token=<REDACTED> --password <REDACTED>")
    assert khs.redact("deploy --password=hunter2") == "deploy --password=<REDACTED>"
    assert khs.redact("run --api-key sk-1234567890 --secret s3cr3t") == (
        "run --api-key <REDACTED> --secret <REDACTED>")
    assert "hunter2" not in khs.redact("password=hunter2")
    assert khs.redact("git status --short") == "git status --short"


def test_redact_masks_auth_header_and_provider_tokens():
    header = ("curl -H 'Authorization: token sgp_local_"
              "21caa5a8c2fdce18911a098fdc40a7fa61ca2466' api")
    assert khs.redact(header) == "curl -H 'Authorization: token <REDACTED>' api"
    assert khs.redact("export GITHUB=ghp_" + "a" * 36) == (
        "export GITHUB=<REDACTED>")
    assert khs.redact("use sk-" + "b" * 20) == "use <REDACTED>"
    assert khs.redact("aws AKIA" + "C" * 16) == "aws <REDACTED>"


def test_iter_calls_redacts_by_default(db: Path):
    secret = "token=sk-live-1234567890"
    con = sqlite3.connect(db)
    con.execute("insert into part values ('p12', 's1', 2100, ?)",
                (json.dumps({"type": "tool", "tool": "bash",
                             "state": {"status": "completed",
                                       "input": {"command": f"curl {secret}"}}}),))
    con.commit()
    con.close()
    con = khs.open_db(str(db))
    try:
        masked = list(khs.iter_calls(con))
        plain = list(khs.iter_calls(con, redact_secrets=False))
    finally:
        con.close()
    assert any("sk-live" not in row["command"] and "<REDACTED>" in row["command"]
               for row in masked)
    assert any("sk-live-1234567890" in row["command"] for row in plain)


def test_main_no_redact_keeps_command(db: Path, tmp_path: Path):
    out = tmp_path / "s.json"
    rc = khs.main(["--db", str(db), "--json", str(out), "--no-redact", "--quiet"])
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1


def test_schema_flag_prints_stable_json_schema(capsys):
    assert khs.main(["--schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["properties"]["schema_version"]["const"] == 1
    assert "families" in schema["required"]


def test_main_writes_schema_version(db: Path, tmp_path: Path):
    out = tmp_path / "s.json"
    assert khs.main(["--db", str(db), "--json", str(out), "--quiet"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["schema_version"] == 1

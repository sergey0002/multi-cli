"""C6: дедуп, --results, символы, токен-бюджет."""
import json
from pathlib import Path

from multi_cli import exec as exec_mod
from multi_cli import search as search_mod
from multi_cli import store
from multi_cli.plugins import _dedup


def run_json(capsys, argv):
    code = exec_mod.main(argv)
    out = capsys.readouterr().out
    rows, meta = [], {}
    for line in out.splitlines():
        obj = json.loads(line)
        if "_meta" in obj:
            meta = obj["_meta"]
        else:
            rows.append(obj)
    return code, rows, meta


class TestDedup:
    def test_record_and_lookup(self):
        sha = _dedup.sha256_text("hello world")
        store.spill("a1", "stdout", "hello world")   # тело в индексе
        _dedup.record("a1", "stdout", sha)
        rec = _dedup.lookup(sha, "stdout", 0.5, current_id="other")
        assert rec and rec["id"] == "a1"
        # свой же id — не дубль
        assert _dedup.lookup(sha, "stdout", 0.5, current_id="a1") is None

    def test_lookup_requires_body_present(self, tmp_path):
        sha = _dedup.sha256_text("zzz")
        _dedup.record("ghost", "stdout", sha)   # файла ghost.stdout нет
        assert _dedup.lookup(sha, "stdout", 0.5) is None

    def test_ttl_expired(self):
        import datetime
        sha = _dedup.sha256_text("ttl-test")
        # запись со старым ts
        old = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.timedelta(hours=2)).isoformat()
        p = store.day_dir() / "_dedup.jsonl"
        with open(p, "a") as fh:
            fh.write(json.dumps({"id": "x", "channel": "stdout",
                                 "sha": sha, "ts": old}) + "\n")
        # тело есть
        store.spill("x", "stdout", "ttl-test")
        assert _dedup.lookup(sha, "stdout", 0.5) is None
        assert _dedup.lookup(sha, "stdout", 0) is not None  # 0 = бессрочно

    def test_channel_mismatch_and_range_refs_flag(self):
        sha = _dedup.sha256_text("ch")
        store.spill("c1", "read", "ch")
        _dedup.record("c1", "read", sha, lines=[1, 1])
        assert _dedup.lookup(sha, "stdout", 0.5) is None
        assert _dedup.lookup(sha, "read", 0.5, range_refs=False) is None
        assert _dedup.lookup(sha, "read", 0.5, range_refs=True) is not None

    def test_bad_ts_treated_stale(self):
        sha = _dedup.sha256_text("badts")
        store.spill("b1", "stdout", "badts")
        p = store.day_dir() / "_dedup.jsonl"
        with open(p, "a") as fh:
            fh.write(json.dumps({"id": "b1", "channel": "stdout",
                                 "sha": sha, "ts": "not-a-date"}) + "\n")
        assert _dedup.lookup(sha, "stdout", 0.5) is None

    def test_config_flags(self):
        assert _dedup.dedup_enabled({}) is True
        assert _dedup.dedup_enabled({"dedup": {"enabled": False}}) is False
        assert _dedup.range_refs_enabled({}) is True
        assert _dedup.ttl_from({}) == 0.5
        assert _dedup.ttl_from({"dedup": {"ttl_hours": "x"}}) == 0.5

    def test_index_write_error_silent(self, monkeypatch):
        monkeypatch.setattr(store, "day_dir",
                            lambda *a, **k: Path("/proc/nonexistent/x"))
        _dedup.record("z", "stdout", "sha")   # не падает

    def test_cmd_dup_reuses_view(self, capsys):
        # первая команда создаёт view, вторая — дубль
        code1, rows1, _ = run_json(
            capsys, ["--row", "full", "--cmd", "id=d1 :: printf 'aaa\\n\\nbbb\\n'"])
        code2, rows2, _ = run_json(
            capsys, ["--row", "full", "--cmd", "id=d2 :: printf 'aaa\\n\\nbbb\\n'"])
        assert code1 == code2 == 0
        r2 = rows2[0]
        assert r2["stdout"]["dup_of"] == "d1"
        assert r2["stdout"]["path"] is None
        assert r2["processing"]["state"] == "skipped_duplicate"
        assert "same output as id=d1" in r2["hint"]
        if rows1[0].get("view"):
            assert Path(r2["view"]["path"]).read_bytes() == Path(rows1[0]["view"]["path"]).read_bytes()

    def test_read_range_ref(self, capsys, tmp_path):
        f = tmp_path / "big.txt"
        f.write_text("\n".join(f"L{i}" for i in range(20)) + "\n")
        code1, rows1, _ = run_json(capsys, ["--read", f"id=rr1 :: {f} +1 5"])
        code2, rows2, _ = run_json(capsys, ["--read", f"id=rr2 :: {f} +1 5"])
        assert code1 == code2 == 0
        r2 = rows2[0]
        assert r2["read"]["dup_of"] == "rr1"
        assert r2["read"]["lines"] == [1, 5]
        assert "path" not in r2["read"] and "bytes" not in r2["read"]
        assert "already read as id=rr1" in r2["hint"]

    def test_secret_not_indexed(self, capsys):
        run_json(capsys, ["--cmd",
                          "id=s1 :: printf 'api_key = secret123\\n\\n'"])
        sha = _dedup.sha256_text("api_key = secret123\n")
        assert _dedup.lookup(sha, "stdout", 0.5) is None

    def test_raw_not_indexed(self, capsys):
        run_json(capsys, ["--cmd", "id=raw1 :: printf 'uniq\\n\\n'", "--raw"])
        sha = _dedup.sha256_text("uniq\n")
        assert _dedup.lookup(sha, "stdout", 0.5) is None


class TestResultsSearch:
    def test_results_defaults_root_and_include(self, capsys, tmp_path,
                                               monkeypatch):
        # создаём spill-файл
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "res"))
        store.spill("sr1", "stdout", "NEEDLE_IN_SPILL here\n")
        code = search_mod.main(["--results", "--pattern", "NEEDLE_IN_SPILL"])
        out = capsys.readouterr().out
        assert code == 0
        assert "sr1.stdout" in out

    def test_results_with_root_and_include(self, capsys, tmp_path,
                                           monkeypatch):
        monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "res"))
        store.spill("sr2", "stdout", "explicit_root_needle\n")
        code = search_mod.main([
            "--results", "--root", str(tmp_path / "res"),
            "--include", "*.stdout", "--pattern", "explicit_root_needle"])
        out = capsys.readouterr().out
        assert code == 0
        assert "sr2.stdout" in out

    def test_results_help(self, capsys):
        assert search_mod.main(["--help"]) == 0
        assert "--results" in capsys.readouterr().out


class TestSymbols:
    def test_scan_python(self, tmp_path):
        from multi_cli import symbols as sym
        f = tmp_path / "m.py"
        f.write_text("import os\n\nclass A:\n    def go(self):\n"
                     "        pass\n\ndef main():\n    const_x = 1\n")
        rows, meta = sym.scan(str(f))
        names = {(r["kind"], r["name"]) for r in rows}
        assert ("class", "A") in names
        assert ("def", "main") in names
        assert meta["total"] == len(rows)

    def test_scan_missing(self, tmp_path):
        from multi_cli import symbols as sym
        rows, meta = sym.scan(str(tmp_path / "nope.py"))
        assert rows is None and meta == {}

    def test_cli_symbols(self, capsys, tmp_path):
        f = tmp_path / "s.ts"
        f.write_text("function hello() {}\nconst x = 1;\n")
        code = exec_mod.main(["--symbols", str(f)])
        out = capsys.readouterr().out
        assert code == 0
        assert "hello" in out and '"_meta"' in out

    def test_symbols_standalone_only(self, capsys):
        code = exec_mod.main(["--symbols", "x.py", "--cmd", "id=a :: ls"])
        assert code == 2
        obj = json.loads(capsys.readouterr().out)
        assert "standalone" in obj["error"]

    def test_symbols_missing_file(self, capsys):
        code = exec_mod.main(["--symbols", "/nonexistent/x.py"])
        assert code == 2

    def test_read_signatures(self, capsys, tmp_path):
        f = tmp_path / "lib.py"
        f.write_text("def alpha():\n    pass\n\nclass Beta:\n    pass\n")
        code, rows, _ = run_json(capsys, ["--row", "full", "--read",
                                         f"id=sg1 :: {f} signatures"])
        assert code == 0
        vt = Path(rows[0]["view"]["path"]).read_text()
        assert "def alpha" in vt and "class Beta" in vt
        assert rows[0]["total_lines"] == 2

    def test_read_signatures_missing_file(self, capsys):
        code = exec_mod.main(["--read", "id=sg2 :: /nonexistent/x.py signatures"])
        assert code == 1


class TestTokenBudget:
    def test_max_output_tokens_caps(self, cfg_factory, capsys):
        cfg_factory({"max_output_tokens": 10})   # 40 байт cap
        code, rows, meta = run_json(
            capsys, ["--cmd", "id=tb1 :: printf '%s' '" + "x" * 200 + "'"])
        assert code == 0
        # emit_jsonl усёк вывод (truncated) либо строки короткие
        assert meta.get("truncated") is True or len(json.dumps(rows[0])) <= 60

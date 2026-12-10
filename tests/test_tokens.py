"""test_tokens.py — план 19: токен-учёт (T1–T5)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from multi_cli import cli, config, rowview, tokens
from multi_cli.plugins import _metrics, _engine


def _reset(monkeypatch):
    tokens.reset()
    config._WARNED.clear()
    monkeypatch.delenv("MULTI_CLI_TOKENIZER", raising=False)
    return tokens


@pytest.fixture(autouse=True)
def _isolate_tokenizer(monkeypatch):
    """Токенизатор — глобальное состояние: изолируем каждый тест с двух сторон."""
    monkeypatch.delenv("MULTI_CLI_TOKENIZER", raising=False)
    tokens.reset()
    config._WARNED.clear()
    yield
    tokens.reset()
    config._WARNED.clear()


# ---------- T1: модуль tokens ----------

def test_source_is_tiktoken_with_bundled_ranks(monkeypatch):
    _reset(monkeypatch)
    assert tokens.source() == "tiktoken"
    assert tokens.error() == ""


def test_count_golden_checkpoints(monkeypatch):
    _reset(monkeypatch)
    assert tokens.count("hello world") == 2          # [15339, 1917]
    assert tokens.count("def add(a, b):\n    return a + b\n") == 12
    assert tokens.count("Привет, мир! Это русская проза для проверки токенайзера.\n") == 27
    assert tokens.count('{"id":"x","status":"ok","exit":0,"view":{"bytes":12}}\n') == 19


def test_count_is_deterministic_across_processes():
    code = ("from multi_cli import tokens;"
            "print(tokens.count('Привет, мир! Это русская проза.'))")
    first = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, check=True).stdout
    second = subprocess.run([sys.executable, "-c", code], capture_output=True,
                            text=True, check=True).stdout
    assert first == second and int(first) > 0


def test_without_tiktoken_falls_back_to_heuristic(monkeypatch, capsys):
    _reset(monkeypatch)
    monkeypatch.setitem(sys.modules, "tiktoken", None)
    tokens.reset()
    assert tokens.source() == "heuristic"
    assert tokens.count("hello world") == 2      # 11 байт // 4
    assert "tiktoken" in tokens.error()
    # Штатный режим без extra [tokens] — без шума в stderr.
    assert capsys.readouterr().err == ""


def test_explicit_tokenizer_without_extra_warns(monkeypatch, capsys, tmp_path):
    _reset(monkeypatch)
    copy = tmp_path / "ranks.tiktoken"
    copy.write_bytes(tokens.RANKS_PATH.read_bytes())
    monkeypatch.setenv("MULTI_CLI_TOKENIZER", str(copy))
    monkeypatch.setitem(sys.modules, "tiktoken", None)
    tokens.reset()
    assert tokens.source() == "heuristic"
    assert "tokenizer unavailable" in capsys.readouterr().err


def test_env_heuristic_off(monkeypatch):
    _reset(monkeypatch)
    monkeypatch.setenv("MULTI_CLI_TOKENIZER", "heuristic")
    assert tokens.source() == "heuristic"
    assert tokens.count("hello world") == 2


def test_env_override_path_missing_is_heuristic(monkeypatch, capsys):
    _reset(monkeypatch)
    monkeypatch.setenv("MULTI_CLI_TOKENIZER", "/no/such/ranks.tiktoken")
    assert tokens.source() == "heuristic"
    assert "tokenizer ranks not found" in tokens.error()
    assert "bytes//4" in capsys.readouterr().err


def test_env_override_path_valid_skips_sha_check(monkeypatch, tmp_path):
    _reset(monkeypatch)
    copy = tmp_path / "ranks.tiktoken"
    copy.write_bytes(tokens.RANKS_PATH.read_bytes())
    monkeypatch.setenv("MULTI_CLI_TOKENIZER", str(copy))
    assert tokens.source() == "tiktoken"
    assert tokens.count("hello world") == 2
    assert tokens.error() == ""


def test_sha256_mismatch_warns_and_falls_back(monkeypatch, capsys, tmp_path):
    _reset(monkeypatch)
    broken = tmp_path / "broken.tiktoken"
    broken.write_bytes(b"AAAAAAA 0\n")
    monkeypatch.setattr(tokens, "RANKS_PATH", broken)
    assert tokens.source() == "heuristic"
    assert "sha256 mismatch" in tokens.error()
    assert "sha256 mismatch" in capsys.readouterr().err


def test_broken_ranks_do_not_crash(monkeypatch, capsys):
    _reset(monkeypatch)
    monkeypatch.setattr(tokens, "PAT_STR", "(")     # invalid regex
    assert tokens.source() == "heuristic"
    assert tokens.error().startswith(("error", "re.error")) or tokens.error()
    assert "tokenizer unavailable" in capsys.readouterr().err


def test_count_cache_by_sha256(monkeypatch):
    _reset(monkeypatch)
    calls = {"n": 0}
    assert tokens.source() == "tiktoken"
    real = tokens._encoder.encode

    def counted(text, **kw):
        calls["n"] += 1
        return real(text, **kw)

    monkeypatch.setattr(tokens._encoder, "encode", counted)
    assert tokens.count("hello world", "sha-1") == 2
    assert tokens.count("hello world", "sha-1") == 2
    assert calls["n"] == 1


def test_count_cache_evicts_when_full(monkeypatch):
    _reset(monkeypatch)
    for i in range(tokens._CACHE_MAX + 1):
        tokens.count(str(i), f"sha-{i}")
    assert len(tokens._cache) <= tokens._CACHE_MAX


# ---------- tokens.truncate ----------

def test_truncate_no_limit_and_empty():
    assert tokens.truncate("abc", 0) == "abc"
    assert tokens.truncate("", 5) == "abc"[:0]


def test_truncate_fits_and_cuts():
    text = "A" * 100                                  # 13 токенов
    assert tokens.truncate(text, 20) == text
    cut = tokens.truncate(text, 8, " …[cut]")
    assert cut.endswith(" …[cut]")
    assert tokens.count(cut) <= 8


def test_truncate_marker_exceeds_budget():
    assert tokens.truncate("abcdef", 1, " …[cut]") == " …[cut]"


# ---------- T2/T4: config ----------

def test_token_limit_priority_and_defaults(monkeypatch):
    _reset(monkeypatch)
    assert config.token_limit({"truncate_line_tokens": 10, "truncate_line": 300},
                              "truncate_line_tokens", "truncate_line", 75) == 10
    assert config.token_limit({"truncate_line": 300},
                              "truncate_line_tokens", "truncate_line", 75) == 75
    assert config.token_limit({}, "truncate_line_tokens", "truncate_line", 75) == 75
    assert config.token_limit(None, "truncate_line_tokens", "truncate_line", 3) == 3
    assert config.token_limit({"truncate_line": -5},
                              "truncate_line_tokens", "truncate_line", 75) == 0


def test_token_limit_warns_once_per_key(monkeypatch, capsys):
    _reset(monkeypatch)
    config.token_limit({"min_input_length": 100}, "min_input_tokens",
                       "min_input_length", 0)
    config.token_limit({"min_input_length": 100}, "min_input_tokens",
                       "min_input_length", 0)
    err = capsys.readouterr().err
    assert err.count("min_input_length") == 1
    assert "min_input_tokens" in err


def test_defaults_and_shipped_config(monkeypatch, tmp_path):
    config.reset_cache()
    monkeypatch.setenv("MULTI_CLI_CONFIG", str(tmp_path / "none.json"))
    cfg = config.load_config()
    assert cfg["truncate_line"] is None and cfg["truncate_line_tokens"] is None
    assert cfg["min_input_length"] is None and cfg["min_input_tokens"] is None
    assert config.token_limit(cfg, "truncate_line_tokens", "truncate_line", 75) == 75
    config.reset_cache()


def test_row_inline_max_tokens_priority(monkeypatch, capsys):
    _reset(monkeypatch)
    settings = rowview.resolve({"row": {"inline_max_tokens": 5}})
    assert settings["inline_max_tokens"] == 5
    settings = rowview.resolve({"row": {"inline_max_bytes": 400}})
    assert settings["inline_max_tokens"] == 100
    assert "inline_max_bytes" in capsys.readouterr().err
    assert rowview.resolve({})["inline_max_tokens"] == 50


def test_row_inline_tokens_used_for_inline(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("hi\n")
    row = {"id": "a", "stdout": {"path": str(spill), "bytes": 3}}
    settings = rowview.resolve({"row": {"inline_max_tokens": 1}})
    assert "text" not in rowview._shape_row(dict(row), settings)["stdout"]
    settings = rowview.resolve({"row": {"inline_max_tokens": 50}})
    assert rowview._shape_row(dict(row), settings)["stdout"] == {"text": "hi\n"}


@pytest.mark.parametrize("bad", [-1, "x", True, 1.5])
def test_row_inline_tokens_validation(bad):
    assert rowview.validate({"row": {"inline_max_tokens": bad}})


def test_row_inline_bytes_validation_still_works():
    assert rowview.validate({"row": {"inline_max_bytes": -1}})
    assert rowview.validate({"row": {"inline_max_bytes": 0}}) is None


def test_min_input_tokens_in_engine():
    row = {"id": "e1", "cmd": "cat", "status": "ok",
           "stdout": {"path": "", "bytes": 0}}
    out = _engine.process(dict(row), {"min_input_tokens": 10_000})
    assert "min_input_length" in out["processing"]["applied"]


# ---------- T3: метрики ----------

def test_record_row_has_exact_and_legacy_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    spill = tmp_path / "out.txt"
    spill.write_text("hello world\n")
    row = {"id": "m1", "stdout": {"path": str(spill), "bytes": 12,
                                  "sha256": "abc"}}
    _metrics.record_row(row, None)
    rec = [json.loads(line) for line in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_est"] == 3            # 12 // 4 — legacy
    assert rec["tokens_count"] == 3          # 'hello world\n' = 3 токена
    assert rec["tokens_source"] == "tiktoken"


def test_record_row_without_file_uses_est():
    _metrics.record_row({"id": "m2", "stdout": {"bytes": "abc"}}, None)
    rec = [json.loads(line) for line in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_count"] == 0


def test_aggregate_gain_and_emitted_are_exact(tmp_path):
    spill = tmp_path / "out.txt"
    spill.write_text("hello world\n")
    rows = [{"stdout": {"path": str(spill), "bytes": 12},
             "view": {"path": str(spill), "bytes": 12}}]
    agg = _metrics.aggregate(rows)
    assert agg["generic"]["tokens_count"] == 3
    gain = _metrics.gain(rows, {})
    assert gain["raw_tokens"] == 3 and gain["source"] == "tiktoken"
    emitted = _metrics.emitted_gain(rows, [{"id": "x"}])
    assert emitted["baseline_tokens"] == 3
    assert emitted["net_saved"] == 3 - emitted["emitted_tokens"]


def test_emit_metrics_keep_legacy_and_add_exact(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    row = {"id": "a", "stdout": {"bytes": 40}}
    pub = {"id": "a"}
    _metrics.append_emit_metrics([row], [pub], 40)
    records = [json.loads(x) for x in
               Path(_metrics.store.metrics_path()).read_text().splitlines()]
    emit, batch = records[0], records[1]
    assert emit["tokens_baseline"] == 10          # legacy bytes//4
    assert emit["tokens_count_baseline"] == 10    # файла нет → та же эвристика
    assert emit["tokens_source"] == "tiktoken"
    assert batch["tokens_emitted"] == emit["tokens_emitted"] + 10
    assert batch["tokens_count_baseline"] == emit["tokens_count_baseline"]
    assert batch["tokens_source"] == "tiktoken"


def test_summarize_reports_exact_sources_and_reads_legacy(tmp_path):
    legacy = {"kind": "row", "tokens_est": 4}
    exact = {"kind": "emit", "tokens_count_baseline": 10,
             "tokens_count_emitted": 4, "tokens_source": "tiktoken"}
    summary = _metrics.summarize([legacy, exact])
    assert summary["tokens_count_baseline"] == 10
    assert summary["net_saved_count"] == 6
    assert summary["tokens_exact_records"] == 1
    assert summary["tokens_source"] == "tiktoken"
    old = _metrics.summarize([legacy])
    assert old["tokens_count_baseline"] == 0
    assert old["tokens_exact_records"] == 0
    assert old["tokens_source"] == ""


def test_summarize_mixed_sources():
    recs = [{"kind": "emit", "tokens_count_baseline": 1, "tokens_source": "tiktoken"},
            {"kind": "emit", "tokens_count_baseline": 2, "tokens_source": "heuristic"}]
    assert _metrics.summarize(recs)["tokens_source"] == "mixed"


def test_record_hook_and_bench_exact(tmp_path, monkeypatch):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    _metrics.record_hook("post", bytes_baseline=8, bytes_emitted=4,
                         tokens_count_baseline=3, tokens_count_emitted=1)
    rec = [json.loads(x) for x in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_baseline"] == 2 and rec["tokens_count_baseline"] == 3
    assert rec["net_saved_count"] == 2
    _metrics.record_bench("tasks", {"tokens_raw": 4}, 8, emitted_tokens=2)
    rec = [json.loads(x) for x in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_count_emitted"] == 2


def test_record_search_uses_exact_emitted_when_known(monkeypatch, tmp_path):
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(tmp_path / "spill"))
    _metrics.record_search({"bytes_baseline": 40, "bytes_emitted": 8,
                            "tokens_emitted": 1}, 0)
    rec = [json.loads(x) for x in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_count_emitted"] == 1
    _metrics.record_search({"bytes_baseline": 40, "bytes_emitted": 8}, 0)
    rec = [json.loads(x) for x in
           Path(_metrics.store.metrics_path()).read_text().splitlines()][-1]
    assert rec["tokens_count_emitted"] == 2     # 8 // 4


def test_emit_jsonl_reports_exact_tokens(capsys):
    stats = {}
    cli.emit_jsonl([{"id": "a"}], {"failed": 0}, 1024, stats=stats)
    capsys.readouterr()
    assert stats["tokens_emitted"] == tokens.count(
        '{"id": "a"}\n{"_meta": {"failed": 0, "truncated": false, "hint": ""}}\n')


# ---------- T5: max_output_tokens ----------

def test_emit_budget_jsonl_token_budget_is_exact(capsys):
    line = '{"id":"task","status":"ok","exit":0,"v":12345}'
    rows = [{"id": f"r{i}", "text": line} for i in range(300)]
    rc = cli.emit_budget_jsonl(rows, {"failed": 0}, 500_000, stats=None,
                               max_tokens=800)
    out = capsys.readouterr().out
    assert rc == 0
    assert tokens.count(out) <= 800
    assert json.loads(out.splitlines()[-1])["_meta"]["truncated"] is True


def test_emit_budget_jsonl_token_budget_keeps_small_output(capsys):
    rc = cli.emit_budget_jsonl([{"id": "a"}], {"failed": 0}, 1024,
                               max_tokens=8000)
    out = capsys.readouterr().out
    assert rc == 0 and json.loads(out.splitlines()[-1])["_meta"]["truncated"] is False


def test_emit_budget_jsonl_token_budget_marker_only(capsys):
    rows = [{"id": "a", "stdout_text": "x" * 100}]
    rc = cli.emit_budget_jsonl(rows, {"failed": 0}, 500_000, max_tokens=2)
    out = capsys.readouterr().out
    assert rc == 0
    assert json.loads(out.splitlines()[-1])["_meta"]["truncated"] is True


def test_exec_output_respects_token_budget(cfg_factory, capsys, monkeypatch):
    from multi_cli import exec as exec_mod
    cfg_factory({"max_output_tokens": 400, "max_output": 500000,
                 "dedup": {"enabled": False}})
    cmd = "printf '%s' " + "'" + "x" * 4000 + "'"
    assert exec_mod.main(["--cmd", f"id=budget :: {cmd}"]) == 0
    out = capsys.readouterr().out
    assert tokens.count(out) <= 400


def test_max_output_tokens_still_requires_bytes(cfg_factory, capsys):
    from multi_cli import exec as exec_mod
    cfg_factory({"max_output_tokens": 8, "max_output": 10})
    assert exec_mod.main(["--cmd", "id=x :: true"]) == 2
    assert "output" in json.loads(capsys.readouterr().out)["error"]


def test_warn_is_once_per_process(monkeypatch, capsys):
    _reset(monkeypatch)
    tokens._warn("first")
    tokens._warn("second")
    assert capsys.readouterr().err.count("first") == 1


def test_override_ranks_with_blank_line(monkeypatch, tmp_path):
    _reset(monkeypatch)
    copy = tmp_path / "ranks.tiktoken"
    copy.write_bytes(b"\n" + tokens.RANKS_PATH.read_bytes())
    monkeypatch.setenv("MULTI_CLI_TOKENIZER", str(copy))
    assert tokens.source() == "tiktoken"
    assert tokens.count("hello world") == 2


def test_channel_too_big_for_exact_count():
    assert _metrics._channel_text({"path": "/dev/null", "bytes": 9_000_000}) is None


def test_channel_missing_file_is_est():
    assert _metrics._count_channel({"path": "/no/such/file", "bytes": 8}) == 2


def test_config_coerces_deprecated_strings(cfg_factory):
    cfg_factory({"truncate_line": "300", "min_input_length": "40"})
    cfg = config.load_config()
    assert cfg["truncate_line"] == 300 and cfg["min_input_length"] == 40
    assert config.token_limit(cfg, "truncate_line_tokens", "truncate_line", 75) == 75
    assert config.token_limit(cfg, "min_input_tokens", "min_input_length", 0) == 10


def test_config_bad_deprecated_string_becomes_none(cfg_factory):
    cfg_factory({"truncate_line": "bad"})
    assert config.load_config()["truncate_line"] is None


def test_default_ranks_missing_is_silent(monkeypatch, capsys, tmp_path):
    _reset(monkeypatch)
    monkeypatch.setattr(tokens, "RANKS_PATH", tmp_path / "missing.tiktoken")
    assert tokens.source() == "heuristic"
    assert "not found" in tokens.error()
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("key", ["truncate_line_tokens", "min_input_tokens",
                                 "truncate_line", "min_input_length"])
@pytest.mark.parametrize("bad", [-1, True, 1.5])
def test_exec_rejects_bad_token_config(cfg_factory, capsys, key, bad):
    from multi_cli import exec as exec_mod
    cfg_factory({key: bad})
    assert exec_mod.main(["--cmd", "id=bad-cfg :: true"]) == 2
    assert key in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("key", ["truncate_line_tokens", "min_input_tokens"])
def test_exec_rejects_bad_token_string(cfg_factory, capsys, key):
    from multi_cli import exec as exec_mod
    cfg_factory({key: "x"})
    assert exec_mod.main(["--cmd", "id=bad-cfg :: true"]) == 2
    assert key in json.loads(capsys.readouterr().out)["error"]


def test_exec_accepts_zero_token_limits(cfg_factory, capsys):
    from multi_cli import exec as exec_mod
    cfg_factory({"truncate_line_tokens": 0, "min_input_tokens": 0})
    assert exec_mod.main(["--cmd", "id=ok-cfg :: true"]) == 0
    capsys.readouterr()


def test_default_row_config_does_not_warn_about_deprecated_key(monkeypatch, capsys,
                                                              tmp_path):
    config.reset_cache()
    monkeypatch.setenv("MULTI_CLI_CONFIG", str(tmp_path / "missing.json"))
    cfg = config.load_config()
    settings = rowview.resolve(cfg)
    assert settings["inline_max_tokens"] == 50
    assert capsys.readouterr().err == ""
    config.reset_cache()

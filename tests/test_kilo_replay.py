"""План 26 §0.1: реплей истории Kilo — тупики и реальная экономия токенов.

Команды и размеры вывода берутся из ``benchmark/kilo-history-stats.json``
(сырых выводов в репозитории нет), вывод синтезируется из реальных форм;
прогоняются все вариации команд (обёртки, пайпы, ошибки, пустой вывод).
"""
import pytest

from scripts.kilo_replay import audit_row, replay, synthesize, variations


@pytest.fixture(scope="module")
def report():
    return replay(limit=120, variation_limit=0)


def test_variations_cover_wrappers_and_failures():
    labels = {label for label, *_ in variations("pytest -q")}
    assert {"base", "cd", "env", "timeout", "nohup", "nice", "pipe",
            "stderr_merge", "or_true", "shell_c", "path_prefix",
            "failure", "empty"} <= labels


def test_replay_has_no_dead_ends(report):
    assert report["runs"] >= 120 * 10
    assert report["dead_ends"] == {}, report["examples"]


def test_replay_wrappers_keep_the_same_plugin(report):
    assert report["wrapper_mismatch"] == []


def test_replay_measures_real_savings(report):
    assert report["raw_tokens"] > 0
    assert 0 < report["published_tokens"] < report["raw_tokens"]
    assert report["history"]["saved_pct"] > 0
    assert report["history"]["plugin_covered_pct"] > 0


def test_synth_makes_repeated_lines_unique():
    text = synthesize("generic", 5000, {"generic": ["same line\n"]}, "seed")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) > 10
    assert len(set(lines)) == len(lines)


def test_audit_detects_truncation_without_reference(tmp_path):
    view = tmp_path / "x.view"
    view.write_text("head\n… [10 lines omitted]\ntail\n", encoding="utf-8")
    row = {"exit": 0, "hint": "окно", "stdout": {"path": "/tmp/x.stdout"},
           "view": {"path": str(view)},
           "processing": {"applied": [], "plugin": "generic"}}
    assert "truncated_without_reference" in audit_row(row, "raw", "")


def test_audit_accepts_truncation_with_path_hint(tmp_path):
    view = tmp_path / "x.view"
    view.write_text("head\n… [10 lines omitted]\ntail\n", encoding="utf-8")
    row = {"exit": 0, "hint": "полный вывод: /tmp/x.stdout",
           "stdout": {"path": "/tmp/x.stdout"},
           "view": {"path": str(view)},
           "processing": {"applied": [], "plugin": "generic"}}
    assert audit_row(row, "raw", "") == []


def test_audit_detects_failure_without_reason():
    row = {"exit": 1, "hint": "", "stdout": {"path": "/tmp/x"},
           "processing": {"applied": [], "plugin": "generic"}}
    assert "failure_without_reason" in audit_row(row, "raw", "")


def test_audit_detects_refuse_without_original():
    row = {"exit": 0, "hint": "", "stdout": {"path": "/tmp/x"},
           "processing": {"applied": ["refuse:not a script file"],
                          "plugin": "script/python-file"}}
    assert "refuse_without_original" in audit_row(row, "raw", "")

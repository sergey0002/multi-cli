"""E1–E3: реестр ассортимента и скрипт выбора без истории Kilo."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import plugin_assortment as pa

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def registry():
    return json.loads(pa.REGISTRY.read_text(encoding="utf-8"))


def test_registry_covers_builtin_plugins_and_tiers(registry):
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    builtin = {cls.name for cls in _pyplugin.PLUGINS.values()}
    entries = {item["id"]: item for item in registry["plugins"]}
    assert builtin <= set(entries), sorted(builtin - set(entries))
    assert sum(1 for item in entries.values() if item["status"] == "tier-a") == 6
    assert sum(1 for item in entries.values() if item["status"] == "tier-b") == 14
    assert sum(1 for item in entries.values() if item["status"] == "builtin") == len(builtin)
    assert registry["schema"] == 1
    assert registry["sources"]


def test_registry_entries_are_well_formed(registry):
    vocabulary = set(registry["attrs_vocabulary"])
    for item in registry["plugins"]:
        assert item["id"] and item["caption"] and item["status"] in {
            "builtin", "tier-a", "tier-b"}
        assert len(item["caption"]) <= 80 and item["caption"].isascii()
        assert set(item["attrs"]) <= vocabulary
        assert item["evidence"], item["id"]


def test_score_is_deterministic_and_ordered(registry):
    first = pa.score(registry["plugins"])
    second = pa.score(registry["plugins"])
    assert [item["id"] for item in first] == [item["id"] for item in second]
    priorities = [item["priority"] for item in first]
    assert priorities == sorted(priorities, reverse=True)
    assert all(0.0 <= value <= 100.0 for value in priorities)
    assert {item["confidence"] for item in first} <= {"low", "medium", "high"}


def test_score_uses_ratchet_then_tier_then_family():
    entries = [
        {"id": "a/x", "family": "git", "status": "builtin", "attrs": [],
         "evidence": {"ratchet": {"saving_pct": 90}}},
        {"id": "b/y", "family": "git", "status": "tier-a", "attrs": [],
         "evidence": {"impact": 0.9}},
        {"id": "c/z", "family": "nope", "status": "builtin", "attrs": [],
         "evidence": {}},
    ]
    rated = pa.score(entries, family_volume={"git": 1.0})
    assert rated[0]["confidence"] == "high"
    assert rated[1]["confidence"] == "medium"
    assert rated[2]["confidence"] == "low"
    assert rated[2]["factors"]["volume"] == 0.4


def test_select_attrs_covers_requested_mass(registry):
    rated = pa.score(registry["plugins"])
    total = sum(item["priority"] for item in rated if item["attrs"])
    picked = pa.select_attrs(rated, coverage=0.95)
    covered = sum(item["mass"] for item in picked)
    assert covered / total >= 0.95
    assert all(item["covers"] for item in picked)
    assert len({item["attr"] for item in picked}) == len(picked)


def test_select_attrs_stops_at_coverage():
    entries = [
        {"id": "a/1", "family": "a", "status": "tier-a", "attrs": ["x"],
         "evidence": {"impact": 1.0}},
        {"id": "b/2", "family": "b", "status": "tier-a", "attrs": ["y"],
         "evidence": {"impact": 0.1}},
    ]
    rated = pa.score(entries)
    picked = pa.select_attrs(rated, coverage=0.5)
    assert [item["attr"] for item in picked] == ["x"]


def test_family_volume_without_benchmark(monkeypatch):
    monkeypatch.setattr(pa, "BENCH", ROOT / "no-such.json")
    assert pa._family_volume() == {}


def test_family_volume_shares_from_report(monkeypatch, tmp_path):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"results": [{"id": "git-a"}, {"id": "git-b"},
                                              {"id": "read-c"}]}), encoding="utf-8")
    monkeypatch.setattr(pa, "BENCH", report)
    assert pa._family_volume() == {"git": 1.0, "read": 0.5}


def test_registry_matches_generator():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_plugin_assortment.py"),
         "--check"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "assortment: ok" in proc.stdout


def test_cli_json_and_markdown_and_top():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plugin_assortment.py"), "--json",
         "--top", "3"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert len(payload["candidates"]) == 3
    assert payload["attrs"]
    markdown = pa.render_markdown(payload["candidates"], payload["attrs"], 0.95)
    assert "## 1. Кандидаты" in markdown and "## 2. Атрибуты" in markdown


def test_markdown_lists_every_candidate():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plugin_assortment.py")],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("\n| ") >= 76


def test_validate_registry_rejects_bad_data():
    with pytest.raises(ValueError, match="неподдерживаемая версия"):
        pa.validate_registry({"schema_version": 2, "plugins": []})
    with pytest.raises(ValueError, match="не содержит plugins"):
        pa.validate_registry({"schema_version": 1})
    with pytest.raises(ValueError, match="нет полей"):
        pa.validate_registry({"schema_version": 1, "plugins": [{"id": "a/b"}]})
    with pytest.raises(ValueError, match="дубликат id"):
        pa.validate_registry({"plugins": [
            {"id": "a/b", "family": "a", "argv_prefix": [], "status": "tier-a",
             "caption": "x", "attrs": [], "evidence": {}},
            {"id": "a/b", "family": "a", "argv_prefix": [], "status": "tier-a",
             "caption": "x", "attrs": [], "evidence": {}}]})
    with pytest.raises(ValueError, match="неизвестный status"):
        pa.validate_registry({"plugins": [
            {"id": "a/b", "family": "a", "argv_prefix": [], "status": "weird",
             "caption": "x", "attrs": [], "evidence": {}}]})


def test_validate_registry_accepts_legacy_without_version():
    entry = {"id": "a/b", "family": "a", "argv_prefix": [], "status": "tier-a",
             "caption": "x", "attrs": [], "evidence": {}}
    assert pa.validate_registry({"plugins": [entry]}) == [entry]


def test_load_kilo_versions_and_shares(tmp_path):
    report = tmp_path / "kilo.json"
    report.write_text(json.dumps({
        "schema_version": 1,
        "families": [{"family": "git status", "tokens": 600},
                     {"family": "pytest", "tokens": 300},
                     {"family": "empty", "tokens": 0}],
    }), encoding="utf-8")
    assert pa.load_kilo(report) == {"git status": 0.6667, "pytest": 0.3333}
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"families": [{"family": "git", "tokens": 10}]}),
                      encoding="utf-8")
    assert pa.load_kilo(legacy) == {"git": 1.0}
    future = tmp_path / "future.json"
    future.write_text(json.dumps({"schema_version": 99, "families": []}),
                      encoding="utf-8")
    with pytest.raises(ValueError, match="неподдерживаемая версия"):
        pa.load_kilo(future)


def test_cli_kilo_candidates_out_and_json(tmp_path):
    kilo = tmp_path / "kilo.json"
    kilo.write_text(json.dumps({
        "schema_version": 1,
        "families": [{"family": "git", "tokens": 100}]}), encoding="utf-8")
    out = tmp_path / "assortment.md"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plugin_assortment.py"),
         "--candidates", str(pa.REGISTRY), "--kilo", str(kilo),
         "--out", str(out), "--top", "2"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert out.exists() and "## 1. Кандидаты" in out.read_text(encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plugin_assortment.py"), "--json",
         "--top", "1"], capture_output=True, text=True)
    assert json.loads(proc.stdout)["schema_version"] == 1

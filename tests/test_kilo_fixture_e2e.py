"""F3: e2e на синтетическом fixture Kilo без реальной базы."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "kilo_history_stats", ROOT / "scripts" / "kilo_history_stats.py")
khs = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(khs)

FIXTURE = ROOT / "tests" / "fixtures" / "kilo" / "sample.db"


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    out_json = tmp_path_factory.mktemp("kilo") / "stats.json"
    out_md = tmp_path_factory.mktemp("kilo") / "stats.md"
    rc = khs.main(["--db", str(FIXTURE), "--json", str(out_json),
                   "--md", str(out_md), "--quiet"])
    assert rc == 0
    return json.loads(out_json.read_text(encoding="utf-8")), out_md.read_text(encoding="utf-8")


def test_fixture_report_totals_and_families(report):
    data, markdown = report
    assert data["schema_version"] == 1
    assert data["totals"]["calls"] == 9
    assert data["totals"]["noise_calls"] == 1
    families = {row["family"]: row for row in data["families"]}
    assert families["git status"]["calls"] == 2
    assert families["pytest"]["errors"] == 1
    assert "## Топ семейств по токенам вывода" in markdown
    assert "git status" in markdown


def test_fixture_report_masks_secrets(report):
    data, markdown = report
    blob = json.dumps(data, ensure_ascii=False) + markdown
    assert "abc123456789" not in blob
    assert "<REDACTED>" in blob

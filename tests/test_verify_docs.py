"""D3: scripts/verify_docs.py сверяет документацию с кодом."""
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import verify_docs

ROOT = Path(__file__).resolve().parents[1]


def test_verify_docs_script_is_green():
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_docs.py")],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "verify_docs: ok" in proc.stdout


def test_missing_and_unknown_config_keys_are_reported(tmp_path, monkeypatch):
    doc = tmp_path / "02-cli-config.md"
    doc.write_text("| `nope` | 1 | выдуманный ключ |\n", encoding="utf-8")
    monkeypatch.setattr(verify_docs, "DOC", doc)
    problems = verify_docs.config_key_problems()
    assert any("не описан" in p for p in problems)
    assert any("nope" in p and "отсутствует в DEFAULT_CONFIG" in p for p in problems)


def test_yaml_files_in_package_are_reported(tmp_path, monkeypatch):
    pkg = tmp_path / "multi_cli" / "plugins" / "x" / "manifests"
    pkg.mkdir(parents=True)
    (pkg / "a.yml").write_text("name: x\n", encoding="utf-8")
    monkeypatch.setattr(verify_docs, "ROOT", tmp_path)
    problems = verify_docs.yaml_problems()
    assert any("YAML-манифест" in p for p in problems)


def test_stale_references_only_in_current_docs(tmp_path, monkeypatch):
    state = tmp_path / "doc" / "state"
    state.mkdir(parents=True)
    (state / "99-test.md").write_text(
        "привязка к _manifest в актуальном документе\n", encoding="utf-8")
    (state / "99-history.md").write_text(
        "модуль _manifest удалён в ред. 2.5\n", encoding="utf-8")
    monkeypatch.setattr(verify_docs, "ROOT", tmp_path)
    problems = verify_docs.stale_reference_problems()
    assert len(problems) == 1
    assert "99-test.md:1" in problems[0]


def test_main_reports_problems_and_exits_nonzero(monkeypatch, capsys):
    monkeypatch.setattr(verify_docs, "config_key_problems",
                        lambda: ["02-cli-config.md: ключ 'x' не описан"])
    assert verify_docs.main() == 1
    assert "не описан" in capsys.readouterr().out
    monkeypatch.setattr(verify_docs, "config_key_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "yaml_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "stale_reference_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "subkey_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "version_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "enum_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "hints_key_problems", lambda: [])
    assert verify_docs.main() == 0
    assert "verify_docs: ok" in capsys.readouterr().out

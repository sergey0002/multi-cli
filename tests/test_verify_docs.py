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
    monkeypatch.setattr(verify_docs, "references_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "references_catalog_problems", lambda: [])
    monkeypatch.setattr(verify_docs, "skill_copy_problems", lambda: [])
    assert verify_docs.main() == 0
    assert "verify_docs: ok" in capsys.readouterr().out


def test_references_config_and_facts_are_checked(tmp_path, monkeypatch):
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "config.md").write_text("| `timeout` | 60 |\n", encoding="utf-8")
    (refs / "output.md").write_text("original_only\n", encoding="utf-8")
    (refs / "plugins.md").write_text("answers original_only\n", encoding="utf-8")
    monkeypatch.setattr(verify_docs, "REFERENCES", refs)
    problems = verify_docs.references_problems()
    assert any("tail_lines_error" in p for p in problems)
    assert any("multi-metrics" in p for p in problems)
    assert any("answer.max_items" in p for p in problems)


def test_skill_copy_sync_and_mismatch(tmp_path, monkeypatch):
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "a.md").write_text("one\n", encoding="utf-8")
    skill = tmp_path / "SKILL.md"
    skill.write_text("skill\n", encoding="utf-8")
    kilo = tmp_path / ".kilo" / "skills" / "multi-cli"
    monkeypatch.setattr(verify_docs, "REFERENCES", refs)
    monkeypatch.setattr(verify_docs, "SKILL_SRC", skill)
    monkeypatch.setattr(verify_docs, "KILO_SKILL", kilo)
    assert verify_docs.skill_copy_problems()  # копии ещё нет
    verify_docs.sync_skill_copy()
    assert verify_docs.skill_copy_problems() == []
    (refs / "a.md").write_text("two\n", encoding="utf-8")
    problems = verify_docs.skill_copy_problems()
    assert len(problems) == 1 and "расходится" in problems[0]

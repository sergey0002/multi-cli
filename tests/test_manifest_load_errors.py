"""P0 (план 20): ветки ошибок загрузки манифестов.

Покрытие: битый YAML / не-mapping / отсутствие name|match.argv_prefix —
в обычном режиме ошибка в отчёте, манифест пропущен; в strict — ManifestError.
Путь без pyyaml делегирует builtin_snapshot.
"""
from pathlib import Path

import pytest

from multi_cli import builtin_snapshot
from multi_cli.plugins import (
    ManifestError,
    load_manifests,
    manifest_errors,
    reset_cache,
)
from multi_cli.plugins import _manifest


@pytest.fixture
def isolated_manifests(tmp_path, monkeypatch):
    d = tmp_path / "manifests"
    d.mkdir()
    monkeypatch.setenv("MULTI_CLI_PLUGINS", str(d))
    monkeypatch.setattr(_manifest, "_BUILTIN_ROOT", Path("/nonexistent"))
    reset_cache()
    yield d
    reset_cache()


def _write(d: Path, body: str) -> None:
    (d / "demo.yml").write_text(body, encoding="utf-8")


def test_broken_yaml_is_reported_and_skipped(isolated_manifests):
    _write(isolated_manifests, "name: [unclosed\nmatch: {")
    assert load_manifests(force=True) == []
    assert any("не удалось прочитать YAML" in e for e in manifest_errors())


def test_broken_yaml_strict_raises(isolated_manifests):
    _write(isolated_manifests, "name: [unclosed\nmatch: {")
    with pytest.raises(ManifestError, match="не удалось прочитать YAML"):
        load_manifests(force=True, strict=True)


def test_non_mapping_is_reported(isolated_manifests):
    _write(isolated_manifests, "- just\n- a list\n")
    assert load_manifests(force=True) == []
    assert any("должен быть отображением" in e for e in manifest_errors())


def test_non_mapping_strict_raises(isolated_manifests):
    _write(isolated_manifests, "- just\n- a list\n")
    with pytest.raises(ManifestError, match="должен быть отображением"):
        load_manifests(force=True, strict=True)


def test_missing_required_fields_is_reported(isolated_manifests):
    _write(isolated_manifests, "name: demo/x\nmatch: {}\n")
    assert load_manifests(force=True) == []
    assert any("обязательные поля" in e for e in manifest_errors())


def test_missing_required_fields_strict_raises(isolated_manifests):
    _write(isolated_manifests, "name: 42\n")
    with pytest.raises(ManifestError, match="обязательные поля"):
        load_manifests(force=True, strict=True)


def test_yaml_less_path_uses_builtin_snapshot(isolated_manifests, monkeypatch):
    _write(isolated_manifests, "name: demo/x\nmatch: {argv_prefix: [demo-x]}\n")
    monkeypatch.setattr(_manifest, "yaml", None)
    monkeypatch.setattr(
        builtin_snapshot, "load",
        lambda path: {"name": "demo/x", "match": {"argv_prefix": ["demo-x"]}},
    )
    manifests = load_manifests(force=True)
    assert [m["name"] for m in manifests] == ["demo/x"]
    assert manifest_errors() == ()


def test_yaml_less_path_reports_invalid_snapshot(isolated_manifests, monkeypatch):
    _write(isolated_manifests, "name: demo/x\nmatch: {argv_prefix: [demo-x]}\n")
    monkeypatch.setattr(_manifest, "yaml", None)
    monkeypatch.setattr(builtin_snapshot, "load", lambda path: ["not", "dict"])
    assert load_manifests(force=True) == []
    assert any("должен быть отображением" in e for e in manifest_errors())

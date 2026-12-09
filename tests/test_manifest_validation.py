"""P0 (план 20): валидация манифестов — неизвестный ключ = ошибка.

Покрытие: встроенные манифесты чистые; неизвестный ключ записывается в отчёт
и не ломает загрузку; strict-режим бросает ManifestError; новые ключи плана 20
(capabilities/children/caption/table) разрешены; reset_cache чистит отчёт.
"""
from pathlib import Path

import pytest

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


def _write(d: Path, name: str, body: str) -> None:
    (d / f"{name}.yml").write_text(body, encoding="utf-8")


def test_builtin_manifests_are_clean(monkeypatch):
    monkeypatch.delenv("MULTI_CLI_PLUGINS", raising=False)
    reset_cache()
    manifests = load_manifests(force=True, strict=True)
    assert len(manifests) >= 50
    assert manifest_errors() == ()


def test_unknown_key_is_recorded_but_manifest_loads(isolated_manifests):
    _write(isolated_manifests, "demo", """
name: demo/x
match: {argv_prefix: [demo-x]}
hintt: "опечатка в имени ключа"
""")
    manifests = load_manifests(force=True)
    assert [m["name"] for m in manifests] == ["demo/x"]
    errors = manifest_errors()
    assert len(errors) == 1
    assert "неизвестный ключ манифеста: 'hintt'" in errors[0]


def test_strict_mode_raises_on_unknown_key(isolated_manifests):
    _write(isolated_manifests, "demo", """
name: demo/x
match: {argv_prefix: [demo-x]}
unknown_top: 1
""")
    with pytest.raises(ManifestError, match="unknown_top"):
        load_manifests(force=True, strict=True)


def test_plan20_keys_are_allowed(isolated_manifests):
    _write(isolated_manifests, "demo", """
name: demo/x
match: {argv_prefix: [demo-x]}
caption: "краткая подпись для модели"
capabilities: [lines, table]
children: []
table: {columns: [a]}
original: on_error
""")
    manifests = load_manifests(force=True)
    assert len(manifests) == 1
    assert manifest_errors() == ()


def test_reset_cache_clears_errors(isolated_manifests):
    _write(isolated_manifests, "demo", """
name: demo/x
match: {argv_prefix: [demo-x]}
bad_key: 1
""")
    load_manifests(force=True)
    assert manifest_errors()
    reset_cache()
    assert manifest_errors() == ()

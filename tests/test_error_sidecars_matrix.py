"""Sidecar coverage for every built-in test/lint/build/pkg manifest."""
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import process

def plugin_prefix(name):
    """argv_prefix плагина по имени (замена find_manifest)."""
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    for cls in _pyplugin.PLUGINS.values():
        if getattr(cls, "name", "") == name:
            return list(getattr(cls, "argv_prefix", ()))
    raise KeyError(name)


def builtin_plugin_names():
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    return {getattr(cls, "name", "") for cls in _pyplugin.PLUGINS.values()}


ERROR_PLUGINS = {
    'build/cargo', 'build/cargo-build', 'build/curl', 'build/docker-build',
    'build/npm-i', 'build/npm-install', 'build/npm-run',
    'lint/clippy', 'lint/eslint', 'lint/mypy', 'lint/prettier', 'lint/ruff', 'lint/tsc',
    'pkg/npm-ls', 'pkg/pip-install', 'pkg/pip3-install',
    'test/cargo-test', 'test/go-test', 'test/jest', 'test/jest-npx',
    'test/pytest', 'test/pytest-module', 'test/unittest', 'test/node-test',
}


def test_sidecar_matrix_covers_all_builtin_error_plugins():
    actual = {name for name in builtin_plugin_names()
              if name.startswith(('test/', 'lint/', 'build/', 'pkg/'))}
    assert actual == ERROR_PLUGINS


@pytest.mark.parametrize('name', sorted(ERROR_PLUGINS))
@pytest.mark.parametrize('scenario', ['success', 'failure', 'timeout', 'filter',
                                       'min_length', 'lossless', 'nul', 'json', 'protected', 'stderr'])
def test_error_plugin_sidecar_for_processing_modes(name, scenario):
    prefix = ['python' if value == '*' else value for value in plugin_prefix(name)]
    cmd = ' '.join(prefix)
    ident = 'sidecar-matrix'
    status = 'ok' if scenario in ('success', 'nul', 'json', 'protected') else 'error'
    exit_ = 0 if status == 'ok' else 1
    if scenario == 'timeout':
        status, exit_ = 'timeout', 124
    stdout = {'nul':'raw\x00binary', 'json':'{"ok":true}\n',
              'protected':'api_key=SECRET123456789\n'}.get(scenario, 'ordinary result\n')
    stderr = 'ERROR: stderr diagnostic\n' if scenario == 'stderr' else ''
    cfg = {'min_input_length': 1000} if scenario == 'min_length' else {}
    if scenario == 'lossless':
        cfg['lossless'] = True
    row = {'id':ident, 'cmd':cmd, 'status':status, 'exit':exit_,
           'stdout':store.spill(ident, 'stdout', stdout),
           'stderr':store.spill(ident, 'stderr', stderr)}
    if scenario == 'filter':
        row['filter_expr'] = '|ordinary'
    result = process(row, cfg)
    assert result['processing']['plugin'] == name
    assert result['errors']['count'] == (1 if scenario == 'stderr' else 0)
    saved = Path(result['errors']['file']).read_text()
    assert saved == ('ERROR: stderr diagnostic\n' if scenario == 'stderr' else '')
    assert not result.get('source_error') and not result.get('sidecar_error')


def test_every_error_plugin_duplicate_gets_its_own_empty_sidecar(capsys, monkeypatch, tmp_path):
    import json
    import os
    from multi_cli import exec as executor
    from multi_cli.plugins import _pyplugin
    _pyplugin._ensure_loaded()
    manifests = {getattr(cls, 'name', ''): {'name': getattr(cls, 'name', ''),
                                           'argv_prefix': list(getattr(cls, 'argv_prefix', ()) or ())}
                 for cls in _pyplugin.PLUGINS.values()
                 if getattr(cls, 'name', '') in ERROR_PLUGINS}
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for executable in {('python' if m['argv_prefix'][0] == '*' else m['argv_prefix'][0])
                       for m in manifests.values()}:
        script = bin_dir / executable
        script.write_text('#!/bin/sh\nprintf "ordinary result\\n"\n')
        script.chmod(0o755)
    monkeypatch.setenv('PATH', str(bin_dir) + os.pathsep + os.environ['PATH'])
    args = []
    for index, name in enumerate(sorted(ERROR_PLUGINS)):
        m = manifests[name]
        cmd = ' '.join('python' if x == '*' else x for x in m['argv_prefix'])
        for suffix in ('a', 'b'):
            args += ['--cmd', f'id=matrix-{index}-{suffix} :: {cmd}']
    assert executor.main(["--row", "full", *args]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    rows = [row for row in rows if '_meta' not in row]
    assert len(rows) == 2 * len(ERROR_PLUGINS)
    for index, name in enumerate(sorted(ERROR_PLUGINS)):
        first, second = rows[2*index:2*index+2]
        assert first['processing']['plugin'] == second['processing']['plugin'] == name
        assert second['stdout']['dup_of'] == first['id']
        assert first['errors']['count'] == second['errors']['count'] == 0
        assert first['errors']['file'] != second['errors']['file']
        assert Path(second['errors']['file']).read_bytes() == b''

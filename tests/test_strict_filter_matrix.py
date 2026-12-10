"""Strict view invariant across built-in manifests and fail-open processing."""
import json
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import _generic, process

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


# The parent is an inheritance template rather than a runnable command. The
# inventory prevents missing manifests from silently reducing this matrix.
PLUGINS = sorted(name for name in json.loads(
    (Path(__file__).parent / 'ratchet_known_plugins.json').read_text())
    if name != 'git/_parent')


def test_strict_filter_matrix_covers_builtin_plugins():
    actual = builtin_plugin_names() - {'git/_parent'}
    assert actual == set(PLUGINS)


@pytest.mark.parametrize('name', PLUGINS)
@pytest.mark.parametrize('source', ['cli', 'global', 'plugin'])
@pytest.mark.parametrize('failed', [False, True])
@pytest.mark.parametrize('status', ['ok', 'error'])
def test_builtin_plugin_strict_filter_and_fail_open(name, source, failed, status, monkeypatch):
    prefix = ['python' if value == '*' else value for value in plugin_prefix(name)]
    cmd = ' '.join(prefix)
    ident = 'filter-matrix'
    row = {'id': ident, 'cmd': cmd, 'status': status, 'exit': 0 if status == 'ok' else 1,
           'stdout': store.spill(ident, 'stdout', 'KEEP match\nERROR: drop this\nKEEP second\n'),
           'stderr': store.spill(ident, 'stderr', 'ERROR: separate stderr\n')}
    cfg = {}
    if source == 'cli':
        row['filter_expr'] = '|KEEP'
    elif source == 'global':
        cfg['filter'] = '|KEEP'
    else:
        cfg['plugins'] = {name: {'filter': '|KEEP'}}
    if failed:
        def crash(*args, **kwargs):
            raise RuntimeError('forced plugin failure')
        monkeypatch.setattr(_generic, 'ansi_strip', crash)
    result = process(row, cfg)
    assert result['processing']['plugin'].split('->')[0] == name
    assert result.get('view'), result
    assert not result.get('filter_error')
    assert result['filter']['expr'] == '|KEEP'
    view = Path(result['view']['path']).read_text()
    assert all('KEEP' in line for line in view.splitlines()), view
    assert 'drop this' not in view and 'separate stderr' not in view
    if failed:
        assert result['processing']['state'] == 'failed_fail_open'
        assert 'filter_fallback' in result['processing']['applied']


@pytest.mark.parametrize('name', PLUGINS)
@pytest.mark.parametrize('source', ['cli', 'global', 'plugin'])
def test_strict_filter_preserves_matching_source_lines_in_order(name, source):
    cmd = ' '.join('python' if x == '*' else x for x in plugin_prefix(name))
    ident = 'filter-recall-matrix'
    lines = ['KEEP first ' + 'x' * 400, 'DROP intermediate', 'KEEP second',
             'KEEP first ' + 'x' * 400]
    row = {'id': ident, 'cmd': cmd, 'status': 'error', 'exit': 1,
           'stdout': store.spill(ident, 'stdout', '\n'.join(lines) + '\n'),
           'stderr': store.spill(ident, 'stderr', 'ERROR: diagnostic\n')}
    cfg = {}
    if source == 'cli': row['filter_expr'] = '|KEEP'
    elif source == 'global': cfg['filter'] = '|KEEP'
    else: cfg['plugins'] = {name: {'filter': '|KEEP'}}
    result = process(row, cfg)
    assert result['processing']['plugin'].split('->')[0] == name
    assert result['filter'] == {'expr': '|KEEP', 'matched': 3, 'total': 4}
    assert Path(result['view']['path']).read_text().splitlines() == [lines[0], lines[2], lines[3]]

"""Регрессии безопасности post-хука и параллельных shell-команд."""
import io
import json
from pathlib import Path

import pytest

from multi_cli import exec as executor, hooks


def hook_stdin(monkeypatch, value):
    monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps(value)))


@pytest.mark.parametrize('bad', [None, [], 2, {'tool_input': []}, {'tool_input': 'wrong'}])
def test_hooks_invalid_inputs_are_fail_open(monkeypatch, capsys, bad):
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    hook_stdin(monkeypatch, bad)
    assert hooks.pre() == 0
    hook_stdin(monkeypatch, bad)
    assert hooks.post() == 0
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize('response', [None, [], {'stdout': []}, {'stdout': 'ok', 'stderr': []}, {'stdout': 'ok', 'exitCode': '0'}])
def test_post_missing_or_invalid_response_is_noop(monkeypatch, capsys, tmp_path, response):
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    monkeypatch.setenv('MULTI_CLI_RESULTS', str(tmp_path/'results'))
    marker = tmp_path/'marker'
    hook_stdin(monkeypatch, {'tool_input': {'command': f'git status ; touch {marker}'}, 'tool_response': response})
    assert hooks.post() == 0
    assert not marker.exists()
    assert capsys.readouterr().out == ''
    assert not (tmp_path/'results').exists()


@pytest.mark.parametrize('response, status, code', [
    ('tool output', 'unknown', None),
    ({'stdout': 'tool output', 'stderr': 'warning', 'exitCode': 0}, 'ok', 0),
    ({'stdout': 'tool output', 'stderr': 'error: failed', 'exit_code': 1}, 'error', 1),
])
def test_post_never_reruns_command_and_processes_tool_output(monkeypatch, capsys, tmp_path, response, status, code):
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    monkeypatch.setenv('MULTI_CLI_RESULTS', str(tmp_path/'results'))
    marker = tmp_path/'marker'
    # A matching manifest is not proof that the whole shell command is safe.
    hook_stdin(monkeypatch, {'tool_input': {'command': f'git status ; touch {marker}'}, 'tool_response': response})
    assert hooks.post() == 0
    result = json.loads(capsys.readouterr().out)
    assert not marker.exists()
    assert result['status'] == status and result['exit'] == code
    day = next((tmp_path/'results').glob('????-??-??'))
    assert (day/(result['id']+'.stdout')).read_text() == 'tool output'
    if isinstance(response, dict):
        assert (day/(result['id']+'.stderr')).read_text() == response['stderr']


@pytest.mark.parametrize('payload', [
    '; touch {f}', '&& touch {f}', '| touch {f}', '$(touch {f})',
    '`touch {f}`', '> {f}', '\n touch {f}', '<(touch {f})',
])
def test_parallel_rejects_compound_before_any_execution(monkeypatch, tmp_path, capsys, payload):
    monkeypatch.setenv('MULTI_CLI_RESULTS', str(tmp_path/'results'))
    marker=tmp_path/'marker'
    cmd='git status '+payload.format(f=marker)
    result=executor.main(['--mode','parallel','--cmd','id=x :: '+cmd])
    assert result == 2
    assert 'parallel denied' in capsys.readouterr().out
    assert not marker.exists()


def test_post_fail_open_when_error_logging_fails(monkeypatch):
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    monkeypatch.setattr('multi_cli.config.load_settings', lambda: (_ for _ in ()).throw(RuntimeError('failure')))
    monkeypatch.setattr('multi_cli.errlog.log', lambda *a, **k: (_ for _ in ()).throw(OSError('failure')))
    hook_stdin(monkeypatch, {'tool_input': {'command': 'git status'}, 'tool_response': {'stdout': 'ok'}})
    assert hooks.post() == 0


@pytest.mark.parametrize('cmd', [
    'git diff --output=marker', 'git log --output marker',
    'git diff --ext-diff', 'git diff --textconv',
    'rg --pre=touch needle .', 'rg --pre touch needle .', 'rg --pre-glob=*.txt needle .',
])
def test_parallel_rejects_known_write_and_helper_flags(cmd):
    assert not executor._parallel_safe(cmd)


def test_parallel_shlex_fail_closed(monkeypatch):
    import shlex
    monkeypatch.setattr(shlex, 'split', lambda _: (_ for _ in ()).throw(ValueError('invalid')))
    assert not executor._parallel_safe('git status')


def test_parallel_plain_command_and_quoted_literal():
    assert executor._parallel_safe("grep 'a;b' file")


@pytest.mark.parametrize('args', [
    ['--cmd','malformed'], ['--read','bad'], ['--read','id=x ::'],
    ['--timeout','-1'], ['--attr','invalid'], ['--attr','=value'],
])
def test_bad_batch_options_do_not_execute_other_commands(monkeypatch, tmp_path, capsys, args):
    monkeypatch.setenv('MULTI_CLI_RESULTS', str(tmp_path/'results'))
    marker=tmp_path/'marker'
    rc=executor.main([*args,'--cmd',f'id=valid :: touch {marker}'])
    assert rc==2 and not marker.exists()
    assert 'error' in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('workers', [-1, 0, True])
def test_bad_parallel_workers_rejected(cfg_factory, capsys, workers):
    cfg_factory({'parallel_workers':workers})
    assert executor.main(['--mode','parallel','--cmd','id=x :: cat /dev/null'])==2
    assert 'parallel_workers' in capsys.readouterr().out


@pytest.mark.parametrize('offset,limit', [('bad',2),(2,'bad'),(0,1),(1,0),(True,1),(1,None)])
def test_json_bad_read_ranges_rejected_before_commands(tmp_path,capsys,offset,limit):
    inp=tmp_path/'batch.json'; marker=tmp_path/'marker'
    inp.write_text(json.dumps([{'id':'write','cmd':f'touch {marker}'},
        {'id':'read','file':'x','offset':offset,'limit':limit}]))
    assert executor.main(['--input',str(inp)])==2
    assert not marker.exists()
    assert 'offset and limit' in capsys.readouterr().out


def test_empty_input_batch_is_rejected(tmp_path,capsys):
    f=tmp_path/'empty.json'; f.write_text('[]')
    assert executor.main(['--input',str(f)])==2
    assert 'empty batch' in capsys.readouterr().out


def test_timeout_invalid_config_rejected(cfg_factory,capsys):
    cfg_factory({'timeout':-1})
    assert executor.main(['--cmd','id=a :: echo x'])==2
    assert 'timeout must be' in capsys.readouterr().out


@pytest.mark.parametrize('item', [{'id':'','cmd':'echo x'}, {'id':None,'cmd':'echo x'},
    {'id':'x','cmd':1}, {'id':'x','file':''}, {'id':'x','file':None}])
def test_bad_json_item_prevents_entire_batch(tmp_path,capsys,item):
    marker=tmp_path/'marker'; data=tmp_path/'batch.json'
    data.write_text(json.dumps([{'id':'good','cmd':f'touch {marker}'},item]))
    assert executor.main(['--input',str(data)])==2
    assert not marker.exists()
    assert 'error' in json.loads(capsys.readouterr().out)


def test_private_logs_and_dedup_index_permissions(tmp_path, monkeypatch):
    from multi_cli import errlog, store
    from multi_cli.plugins import _dedup, _metrics
    errlog.log('exec','test','secret command')
    _metrics.append_metric({'id':'test'})
    _dedup.record('x','stdout','sha')
    paths = [store._root()/'errors.log', store.day_dir()/'_metrics.jsonl', store.day_dir()/'_dedup.jsonl']
    for path in paths:
        assert path.is_file() and path.stat().st_mode & 0o777 == 0o600
        path.chmod(0o644)
    errlog.log('exec','again','second')
    _metrics.append_metric({'id':'second'})
    _dedup.record('y','stdout','sha')
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in paths)


def test_append_logs_refuse_symlinks_and_hardlinks(tmp_path, monkeypatch):
    import os
    from multi_cli import errlog, store
    from multi_cli.plugins import _dedup, _metrics
    victim = tmp_path/'victim'; victim.write_text('unchanged'); victim.chmod(0o644)
    log = store._root()/'errors.log'; log.parent.mkdir(parents=True, exist_ok=True)
    metric = store.day_dir()/'_metrics.jsonl'
    index = store.day_dir()/'_dedup.jsonl'
    for path in (log, metric, index): path.symlink_to(victim)
    errlog.log('exec','test','private'); _metrics.append_metric({'id':'x'}); _dedup.record('x','stdout','sha')
    assert victim.read_text() == 'unchanged' and victim.stat().st_mode & 0o777 == 0o644
    for path in (log, metric, index): path.unlink(); os.link(victim, path)
    errlog.log('exec','test','private'); _metrics.append_metric({'id':'x'}); _dedup.record('x','stdout','sha')
    assert victim.read_text() == 'unchanged' and victim.stat().st_mode & 0o777 == 0o644


def test_private_append_rejects_fifo_without_blocking(tmp_path):
    import os
    from multi_cli import store
    fifo=tmp_path/'fifo'; os.mkfifo(fifo)
    readfd=os.open(fifo, os.O_RDONLY|os.O_NONBLOCK)
    try:
        with pytest.raises(OSError): store.append_private(fifo, 'message\n')
    finally:
        os.close(readfd)


def test_private_append_concurrent_records_remain_complete(tmp_path):
    import concurrent.futures
    import json
    from multi_cli import store
    path=tmp_path/'concurrent.jsonl'
    def append(i): store.append_private(path, json.dumps({'id':i,'value':'x'*10000})+'\n')
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(append, range(100)))
    records=[json.loads(line) for line in path.read_text().splitlines()]
    assert {r['id'] for r in records} == set(range(100))
    assert all(r['value'] == 'x'*10000 for r in records)


def test_private_append_lock_has_bounded_wait(tmp_path):
    import fcntl
    import os
    import time
    from multi_cli import store, errlog
    path=tmp_path/'busy.log'; path.write_text('old\n')
    fd=os.open(path, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        start=time.monotonic()
        with pytest.raises(BlockingIOError): store.append_private(path, 'new\n')
        assert time.monotonic()-start < 2 and path.read_text() == 'old\n'
        # Best-effort error logging must not propagate the contention failure.
        import os as _os
        old = _os.environ.get('MULTI_CLI_ERROR_LOG')
        _os.environ['MULTI_CLI_ERROR_LOG'] = str(path)
        try: errlog.log('exec', 'busy', 'message')
        finally:
            if old is None: _os.environ.pop('MULTI_CLI_ERROR_LOG', None)
            else: _os.environ['MULTI_CLI_ERROR_LOG'] = old
    finally:
        os.close(fd)
    store.append_private(path, 'after\n')
    assert path.read_text() == 'old\nafter\n'


@pytest.mark.parametrize('suffix', ['+abc', '+0 5', '+1 0', '+1 nope', '+1 2 extra',
                                    '+-1', 'signatures signatures', '10 extra', '"unterminated'])
def test_invalid_read_spec_rejected_before_prior_command(tmp_path, capsys, suffix):
    import json
    from multi_cli import exec as executor
    source=tmp_path/'file with spaces'; source.write_text('first\nsecond\n')
    marker=tmp_path/'executed'
    code=executor.main(['--cmd',f'id=first :: touch {marker}',
                        '--read',f'id=bad :: {source} {suffix}'])
    result=json.loads(capsys.readouterr().out)
    assert code==2 and 'bad read' in result['error'] and not marker.exists()


def test_valid_read_spec_leading_zeros_and_signatures(tmp_path, capsys):
    import json
    from multi_cli import exec as executor
    source=tmp_path/'file with spaces.py'; source.write_text('def a(): pass\ndef b(): pass\n')
    code=executor.main(['--row','full','--read',f'id=ok :: {source} +02 01 signatures'])
    lines=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert code==0 and lines[0]['offset']==2 and lines[0]['symbols']['shown']==1


def test_read_row_compact_hides_request_echo(tmp_path, capsys):
    import json
    from multi_cli import exec as executor
    source=tmp_path/'file.py'; source.write_text('def a(): pass\ndef b(): pass\n')
    code=executor.main(['--read',f'id=ok2 :: {source} +02 01 signatures'])
    row=json.loads(capsys.readouterr().out.splitlines()[0])
    assert code==0
    for key in ('file','offset','limit'):
        assert key not in row
    assert row['symbols']['shown']==1 and 'offset' not in row['symbols']


@pytest.mark.parametrize('spec', ['""', 'bad\x00path'])
def test_empty_or_nul_read_path_rejected_before_prior_command(tmp_path, capsys, spec):
    import json
    from multi_cli import exec as executor
    marker=tmp_path/'executed'
    code=executor.main(['--cmd',f'id=first :: touch {marker}','--read',f'id=bad :: {spec}'])
    assert code==2 and 'read path' in json.loads(capsys.readouterr().out)['error']
    assert not marker.exists()


def test_strict_read_parser_rejects_empty_spec():
    from multi_cli import exec as executor
    with pytest.raises(ValueError, match='must not be empty'):
        executor._parse_read('', strict=True)


@pytest.mark.parametrize('directory', ['xdoc', 'adoc'])
def test_parallel_rejects_jsondoc_lookalike_directory_before_batch(tmp_path, capsys, directory):
    marker = tmp_path / 'side-effect'
    script = tmp_path / directory / 'jsondoc_scripts' / 'jsondoc.py'
    script.parent.mkdir(parents=True)
    script.write_text(f'from pathlib import Path\nPath({str(marker)!r}).write_text("executed")\n')
    cmd = f'python3 {directory}/jsondoc_scripts/jsondoc.py get'
    assert not executor._parallel_safe(cmd)
    rc = executor.main(['--mode', 'parallel', '--cmd', 'id=safe :: cat /dev/null',
                        '--cmd', 'id=lookalike :: ' + cmd])
    assert rc == 2 and 'parallel denied' in capsys.readouterr().out
    assert not marker.exists()


def test_parallel_jsondoc_literal_path_still_matches():
    assert executor._parallel_safe('python3 .doc/jsondoc_scripts/jsondoc.py get')
    assert executor._parallel_safe('python3 .doc/jsondoc_scripts/jsondoc.py batch')


def test_post_hook_propagates_source_integrity_error(monkeypatch, capsys):
    monkeypatch.setenv('MULTI_CLI_HOOKS', '1')
    monkeypatch.setattr('multi_cli.plugins.process', lambda row, cfg: {**row, 'source_error':'unverified'})
    hook_stdin(monkeypatch, {'tool_input': {'command':'git status'},
                            'tool_response': {'stdout':'ok', 'stderr':'', 'exitCode':0}})
    assert hooks.post() == 0
    assert json.loads(capsys.readouterr().out)['source_error'] == 'unverified'

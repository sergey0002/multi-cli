"""Регрессии dedup и коллизий имён spill."""
import json
from pathlib import Path

from multi_cli import exec as executor, store


def call(capsys, *args):
    # Эти регрессии проверяют служебные поля row (sha256, ratio, based_on),
    # поэтому запрашивают полный формат вместо compact-проекции по умолчанию.
    rc = executor.main(["--row", "full", *args])
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    return rc, [x for x in lines if '_meta' not in x]


def test_distinct_unsafe_and_long_ids_have_distinct_paths(capsys):
    ids=['a.b','a_b', 'x'*64+'1', 'x'*64+'2', '~test']
    args=[]
    for i, name in enumerate(ids):
        args += ['--cmd', f'id={name} :: printf value{i}']
    rc, rows = call(capsys, *args)
    assert rc==0
    assert len({r['stdout']['path'] for r in rows})==len(ids)
    for i,r in enumerate(rows):
        assert Path(r['stdout']['path']).read_text()==f'value{i}'
        assert executor._expand_id(ids[i])==0
        assert capsys.readouterr().out == f'value{i}'
    assert store.storage_id('a_b')=='a_b'


def test_dedup_preserves_different_stderr(capsys):
    rc, rows=call(capsys, '--cmd','id=one :: printf same', '--cmd','id=two :: printf same; printf WARNING >&2')
    assert rc==0
    assert Path(rows[1]['stderr']['path']).read_text()=='WARNING'
    assert Path(rows[1]['stdout']['path']).read_text()=='same'


def test_dedup_distinguishes_filter_settings(capsys, tmp_path):
    f=tmp_path/'values'; f.write_text('one\ntwo\nthree\n')
    rc, a=call(capsys,'--filter','|one','--cmd',f'id=one :: cat {f}')
    rc2,b=call(capsys,'--filter','|two','--cmd',f'id=two :: cat {f}')
    assert rc==rc2==0
    assert Path(a[0]['view']['path']).read_text()=='one'
    assert Path(b[0]['view']['path']).read_text()=='two'


def test_dedup_validates_body_after_overwrite(capsys):
    for ident,text in [('one','original'),('one','changed'),('two','original')]:
        rc, rows=call(capsys,'--cmd',f'id={ident} :: printf {text}')
        assert rc==0
    assert Path(rows[0]['stdout']['path']).read_text()=='original'


def test_reusing_id_clears_stale_view_and_errors(capsys):
    rc, rows=call(capsys,'--cmd',"id=x :: printf 'ERROR: bad\\n'")
    assert rc==0 and rows[0].get('errors')
    rc,rows=call(capsys,'--cmd','id=x :: printf clean')
    assert rc==0
    assert not (store.day_dir()/'x.errors').exists()
    assert not (store.day_dir()/'x.view').exists()


def test_json_compaction_preserves_fields_and_long_nested_lists():
    from multi_cli.plugins import _generic
    value={'name':'project','full_name':'org/project', 'description':'useful',
           'count':65, 'nested':{'rows':list(range(65))}, 'empty':None}
    compact=_generic.json_compact(json.dumps(value, indent=2))
    assert json.loads(compact)==value
    assert _generic.is_json(compact)
    assert not _generic.is_json('{broken')
    assert not _generic.is_json('plain')
    assert not _generic.is_json('')


def test_cat_json_view_is_not_cut(capsys, tmp_path):
    value=[{'id':i,'name':f'row_{i}'} for i in range(65)]
    f=tmp_path/'input.json'; f.write_text(json.dumps(value, indent=2))
    rc, rows=call(capsys, '--cmd',f'id=data :: cat {f}')
    assert rc==0
    r=rows[0]; path=(r.get('view') or r['stdout'])['path']
    assert json.loads(Path(path).read_text()) == value


def test_benchmark_fact_recall_does_not_use_raw_if_view_exists(tmp_path, monkeypatch):
    from multi_cli import bench
    fake={'status':'ok','stdout':store.spill('fact-test','stdout','unique_fact'),
          'stderr':store.spill('fact-test','stderr',''),
          'view':store.spill('fact-test','view','omitted'),'processing':{}}
    monkeypatch.setattr(bench.exec_mod, '_run_cmd', lambda *a, **k: fake)
    report=bench.run_tasks([{'id':'x','cmd':'x','must_preserve':['unique_fact']}], {'dedup':{'enabled':False}})
    assert report['passed']==0
    assert report['results'][0]['missing']==['unique_fact']


def test_expand_full_view_and_dedup(capsys, tmp_path):
    f=tmp_path/'large'; f.write_text(''.join(f'line{i}\n' for i in range(300)))
    rc,a=call(capsys,'--cmd',f'id=orig :: cat {f}')
    assert rc==0 and a[0].get('view')
    rc,b=call(capsys,'--cmd',f'id=copy :: cat {f}')
    assert rc==0 and b[0]['stdout']['dup_of']=='orig'
    for ident in ('orig','copy'):
        assert executor.main(['--expand',ident])==0
        assert capsys.readouterr().out==f.read_text()
        assert executor.main(['--expand',ident,'--view'])==0
        assert capsys.readouterr().out==Path(a[0]['view']['path']).read_text()
    call(capsys,'--cmd','id=orig :: printf replaced')
    assert executor.main(['--expand','copy'])==0
    assert capsys.readouterr().out==f.read_text()
    assert executor.main(['--expand','copy','--view'])==0
    assert 'line0' in capsys.readouterr().out


def test_expand_read_reference_and_invalid_ref(capsys,tmp_path):
    f=tmp_path/'file'; f.write_text('hello\n')
    call(capsys,'--read',f'id=a :: {f}')
    rc,b=call(capsys,'--read',f'id=b :: {f}')
    assert b[0]['read']['dup_of']=='a'
    assert executor.main(['--expand','b'])==0
    assert capsys.readouterr().out=='hello\n'
    store.spill('broken','ref','not json')
    assert executor.main(['--expand','broken'])==2
    capsys.readouterr()
    store.spill('broken','ref',json.dumps({'id':'a','channel':'etc','sha256':'x'}))
    assert executor.main(['--expand','broken'])==2
    capsys.readouterr()
    assert executor.main(['--view','--cmd','id=c :: echo x'])==2
    assert 'requires --expand' in capsys.readouterr().out


def test_expand_view_missing(capsys):
    store.spill('rawonly','stdout','raw')
    assert executor.main(['--expand','rawonly','--view'])==2
    assert 'no spill' in capsys.readouterr().out


def test_expand_duplicate_without_view(capsys):
    call(capsys,'--cmd','id=first :: printf small')
    rc, rows=call(capsys,'--cmd','id=second :: printf small')
    assert rc==0 and rows[0]['stdout'].get('dup_of')=='first'
    assert executor.main(['--expand','second','--view'])==2
    assert 'no spill' in capsys.readouterr().out


def test_gh_pr_projection_supports_unprefixed_numbers():
    from multi_cli import plugins
    data='15201\tTitle A\tbranch\tOPEN\n15202\tTitle B\tbranch\tOPEN\n'
    row={'id':'gh','cmd':'gh pr list','status':'ok','exit':0,
         'stdout':store.spill('gh','stdout',data), 'stderr':store.spill('gh','stderr','')}
    result=plugins.process(row,{})
    body=Path((result.get('view') or result['stdout'])['path']).read_text()
    assert '15201' in body and '15202' in body


def test_git_log_short_count_not_overridden():
    from multi_cli.plugins import pre_rewrite
    for flag in ('-1','-n1','-n 1','--max-count=1'):
        result=pre_rewrite('git log --oneline '+flag,{})
        assert '-n 10' not in result['exec']


def test_git_diff_user_context_and_paths_not_rewritten():
    from multi_cli.plugins import pre_rewrite
    for args in ('','-U4 context.txt','--unified=8 -- file','--stat'):
        command=('git diff '+args).strip()
        assert pre_rewrite(command,{})['exec']==command


import pytest


@pytest.mark.parametrize('tasks', [[], {}, [42], [{'cmd':''}], [{'cmd':1}],
    [{'cmd':'echo ok','must_preserve':'oops'}], [{'cmd':'echo ok','must_preserve':[1]}],
    [{'cmd':'echo ok','id':''}], [{'cmd':'echo ok','id':42}],
    [{'cmd':'echo ok','id':'a'},{'cmd':'echo ok','id':'a'}]])
def test_benchmark_rejects_invalid_task_schema_before_execution(tmp_path,capsys,monkeypatch,tasks):
    from multi_cli import bench
    f=tmp_path/'tasks.json'; f.write_text(json.dumps(tasks))
    monkeypatch.setattr(bench, 'run_tasks', lambda *a, **k: pytest.fail('must not execute'))
    assert bench.main([str(f)])==2
    assert 'error' in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('baseline', ['{bad', '[]', '{"cost_per_success":-1}',
    '{"cost_per_success":"wrong"}', '{"cost_per_success":"nan"}'])
def test_benchmark_rejects_invalid_baseline_before_execution(tmp_path,capsys,monkeypatch,baseline):
    from multi_cli import bench
    f=tmp_path/'tasks.json'; f.write_text('[{"cmd":"echo ok"}]')
    b=tmp_path/'base.json'; b.write_text(baseline)
    monkeypatch.setattr(bench, 'run_tasks', lambda *a, **k: pytest.fail('must not execute'))
    assert bench.main([str(f),'--baseline',str(b)])==2
    assert 'error' in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('args', [['--unknown'],['--baseline'],['--baseline','x','extra']])
def test_benchmark_rejects_unknown_flags_before_execution(tmp_path,capsys,monkeypatch,args):
    from multi_cli import bench
    f=tmp_path/'tasks.json'; f.write_text('[{"cmd":"echo ok"}]')
    monkeypatch.setattr(bench, 'run_tasks', lambda *a, **k: pytest.fail('must not execute'))
    assert bench.main([str(f),*args])==2
    assert 'error' in json.loads(capsys.readouterr().out)


def test_gain_and_metrics_no_view_no_savings(capsys):
    rc,rows=call(capsys,'--gain','--cmd','id=plain :: printf 1234567890123456')
    assert rc==0 and not rows[0].get('view')
    metrics=[json.loads(x) for x in (store.metrics_path()).read_text().splitlines()]
    engine=[m for m in metrics if 'tokens_saved' in m]
    assert engine[-1]['tokens_saved']==0
    emit=[m for m in metrics if m.get('kind')=='batch']
    assert emit and emit[-1]['tokens_emitted']>0
    from multi_cli.plugins import _metrics
    gain=_metrics.gain(rows,{})
    assert gain['saved']==0 and gain['view_tokens']==gain['raw_tokens']


def test_stdout_stderr_raw_byte_exact(capsys):
    rc, rows=call(capsys, '--raw', '--detail','full', '--cmd',
        r"id=bytes :: printf '\000\377A\r\n'; printf '\376\000B' >&2")
    assert rc==0
    r=rows[0]
    assert Path(r['stdout']['path']).read_bytes()==b'\0\xffA\r\n'
    assert Path(r['stderr']['path']).read_bytes()==b'\xfe\0B'
    assert r['stdout_text']=='\0\ufffdA\r\n'
    assert r['stderr_text']=='\ufffd\0B'


def test_binary_stdout_not_deduplicated(capsys):
    cmd=r"printf '\000\377A'"
    rc,rows=call(capsys,'--cmd',f'id=a :: {cmd}','--cmd',f'id=b :: {cmd}')
    assert rc==0
    assert all(Path(r['stdout']['path']).read_bytes()==b'\0\xffA' for r in rows)


@pytest.mark.parametrize('data, spec, expected', [
    (b'first\nlast', '+1 1', b'first\n'),
    (b'first\nlast', '+2 1', b'last'),
    (b'first\r\nsecond\r\nlast', '+1 2', b'first\r\nsecond\r\n'),
    (b'first\nsecond\n', '+2 1', b'second\n'),
])
def test_read_window_preserves_each_line_ending(capsys,tmp_path,data,spec,expected):
    f=tmp_path/'read'; f.write_bytes(data)
    rc, rows=call(capsys,'--read',f'id=read :: {f} {spec}')
    assert rc==0
    assert Path(rows[0]['read']['path']).read_bytes()==expected


def test_read_path_spaces_windows_and_json_input(capsys,tmp_path,cfg_factory):
    cfg_factory({"dedup":{"enabled":False}})
    import shlex
    f=tmp_path/'file with  spaces.txt'; f.write_text('first\nsecond\n')
    for ident, spec in [('plain',str(f)), ('quoted',shlex.quote(str(f))+' +2 1'), ('unquoted',str(f)+' +2 1')]:
        rc,rows=call(capsys,'--read',f'id={ident} :: {spec}')
        assert rc==0
        text=Path(rows[0]['read']['path']).read_text()
        assert text==('first\nsecond\n' if ident=='plain' else 'second\n')
    inp=tmp_path/'in.json'; inp.write_text(json.dumps([{'id':'j','file':str(f),'offset':2,'limit':1}]))
    rc, rows=call(capsys,'--input',str(inp))
    assert rc==0 and Path(rows[0]['read']['path']).read_text()=='second\n'


def test_unterminated_read_quote_fails_gracefully(capsys):
    rc, rows=call(capsys,'--read','id=x :: "unfinished')
    assert rc==2 and 'unbalanced quotes' in rows[0]['error']
    # The legacy helper remains permissive for callers that explicitly use it.
    assert executor._parse_read('"unfinished')[0] == '"unfinished'


def test_empty_filter_result_has_explicit_empty_view(capsys):
    rc,rows=call(capsys,'--filter','|absent','--cmd','id=x :: printf present')
    assert rc==0 and rows[0]['filter']['matched']==0
    assert rows[0].get('view') and Path(rows[0]['view']['path']).read_bytes()==b''


def test_read_dedup_distinguishes_window_and_metadata(capsys,tmp_path):
    f=tmp_path/'lines'; f.write_text('same\nsame\n')
    rc,a=call(capsys,'--read',f'id=a :: {f} +1 1')
    rc,b=call(capsys,'--read',f'id=b :: {f} +2 1')
    assert rc==0 and a[0]['offset']==1 and b[0]['offset']==2
    assert not b[0]['read'].get('dup_of')
    assert 'lines 2-2' in Path(b[0]['view']['path']).read_text()


@pytest.mark.parametrize('suffix', ['', ' signatures'])
def test_raw_read_bypasses_view_and_dedup(capsys,tmp_path,suffix):
    f=tmp_path/'module.py'; f.write_text('def example():\n    pass\n')
    call(capsys,'--read',f'id=orig :: {f}{suffix}')
    rc,rows=call(capsys,'--raw','--read',f'id=raw :: {f}{suffix}')
    assert rc==0 and rows[0]['processing']['state']=='raw_bypass'
    assert 'view' not in rows[0] and rows[0]['read']['path']


def test_strict_filter_keeps_error_sidecar_without_leaking_unmatched_lines(tmp_path, monkeypatch):
    from multi_cli import store
    from multi_cli.plugins import process
    monkeypatch.setenv('MULTI_CLI_RESULTS', str(tmp_path / 'results'))
    stdout = store.spill('strict_err', 'stdout', 'KEEP yes\nERROR: drop-me\n')
    stderr = store.spill('strict_err', 'stderr', '')
    row = process({'id': 'strict_err', 'cmd': 'unknown', 'stdout': stdout,
                   'stderr': stderr, 'status': 'error', 'exit': 1,
                   'filter_expr': '|KEEP'}, {})
    assert Path(row['view']['path']).read_text() == 'KEEP yes'
    assert 'ERROR: drop-me' in Path(row['errors']['file']).read_text()


def test_preview_uses_view_and_does_not_expose_unfiltered_stderr(capsys):
    rc, rows = call(capsys, '--detail', 'preview', '--filter', '|KEEP', '--cmd',
                    "id=preview_filter :: printf 'KEEP yes\\nDROP no\\n'; printf 'SECRET stderr\\n' >&2")
    assert rc == 0
    assert rows[0]['preview']['stdout'] == 'KEEP yes'
    assert rows[0]['preview']['stderr'] == ''


def test_preview_does_not_fallback_if_filtered_view_missing(tmp_path):
    raw = tmp_path / 'raw'; raw.write_text('secret\n')
    assert executor._inline_preview({'stdout': {'path': str(raw)}, 'filter_expr': '|missing'}, {}) is None
    assert executor._inline_preview({'view': {'path': str(tmp_path / 'missing')}}, {}) is None


def test_concurrent_same_id_refused_before_execution_or_read(tmp_path):
    # A separate process holds the advisory lock while both paths are tried.
    import os, subprocess, sys
    lock_ready = tmp_path / 'ready'
    release = tmp_path / 'release'
    root = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ, PYTHONPATH=root)
    child = subprocess.Popen([sys.executable, '-c',
        'import time,sys; from pathlib import Path; from multi_cli import store; '
        'fd=store.acquire_id_lock("shared"); Path(sys.argv[1]).touch(); '
        '\nwhile not Path(sys.argv[2]).exists(): time.sleep(0.01)\n'
        'store.release_id_lock(fd)', str(lock_ready), str(release)], env=env)
    import time
    try:
        deadline = time.monotonic() + 10
        while not lock_ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert lock_ready.exists(), 'child could not acquire lock'
        raw = store.spill('shared', 'stdout', 'previous')
        marker = tmp_path / 'must-not-exist'
        row = executor._run_cmd('shared', f'touch {marker}', {})
        assert row['status'] == 'error' and 'already in use' in row['error']
        assert executor._run_cmd('other', 'printf independent', {})['status'] == 'ok'
        assert not marker.exists() and Path(raw['path']).read_text() == 'previous'
        src = tmp_path / 'read'; src.write_text('new')
        row = executor._run_read('shared', str(src), {})
        assert row['status'] == 'error' and 'already in use' in row['error']
        assert Path(raw['path']).read_text() == 'previous'
    finally:
        release.touch()
        child.wait(timeout=10)
    assert child.returncode == 0
    assert executor._run_cmd('shared', 'printf completed', {})['status'] == 'ok'


def test_id_lock_is_released_on_execution_exception(monkeypatch):
    def fail(*args):
        raise RuntimeError('test failure')
    with pytest.raises(RuntimeError):
        executor._with_id_lock('x', '', {}, fail)
    fd = store.acquire_id_lock('x')
    assert fd is not None
    store.release_id_lock(fd)
    monkeypatch.setattr(store, 'acquire_id_lock', lambda _: (_ for _ in ()).throw(OSError('denied')))
    row = executor._run_cmd('y', 'printf no', {})
    assert row['status'] == 'error' and 'cannot lock id' in row['error']


def test_id_lock_flock_unexpected_error_closes_descriptor(monkeypatch):
    import errno
    from multi_cli import store
    monkeypatch.setattr(store.fcntl, 'flock', lambda *args: (_ for _ in ()).throw(OSError(errno.EIO, 'error')))
    with pytest.raises(OSError):
        store.acquire_id_lock('x')


def test_failed_read_preserves_prior_results(capsys, tmp_path):
    source = tmp_path / 'existing'; source.write_text('one\n')
    rc, rows = call(capsys, '--read', f'id=keep :: {source}')
    assert rc == 0
    read_path = Path(rows[0]['read']['path'])
    view_path = Path(rows[0]['view']['path'])
    original_view = view_path.read_bytes()
    rc, rows = call(capsys, '--read', f'id=keep :: {tmp_path / "missing"}')
    assert rc == 1 and rows[0]['error'] == 'not found'
    assert read_path.read_bytes() == b'one\n' and view_path.read_bytes() == original_view
    rc, rows = call(capsys, '--read', f'id=keep :: {source} +9 1')
    assert rc == 1 and rows[0]['error'] == 'offset beyond EOF'
    assert read_path.read_bytes() == b'one\n' and view_path.read_bytes() == original_view


def test_many_errors_inline_once_and_full_sidecar():
    from multi_cli.plugins import process
    text = ''.join(f'ERROR: issue-{i:02}\ncontext-{i:02}\n' for i in range(20))
    row = process({'id': 'cap', 'cmd': 'unknown', 'status': 'error', 'exit': 1,
                   'stdout': store.spill('cap', 'stdout', text),
                   'stderr': store.spill('cap', 'stderr', '')}, {'ratio_gate': 2.0})
    view = Path(row['view']['path']).read_text()
    assert sum('ERROR: issue-' in line for line in view.splitlines()) == 10
    assert '… 10 more' in view and 'errors_inline_cap' in row['processing']['applied']
    assert all(f'ERROR: issue-{i:02}' in Path(row['errors']['file']).read_text() for i in range(20))
    assert Path(row['stdout']['path']).read_text() == text


def test_many_errors_lossless_does_not_strip_original_lines():
    from multi_cli.plugins import process
    text = ''.join(f'ERROR: issue-{i:02}\n' for i in range(20))
    row = process({'id': 'lossless-cap', 'cmd': 'unknown', 'status': 'error', 'exit': 1,
                   'stdout': store.spill('lossless-cap', 'stdout', text),
                   'stderr': store.spill('lossless-cap', 'stderr', '')},
                  {'lossless': True, 'ratio_gate': 2.0})
    assert 'errors_inline_cap' not in row['processing']['applied']
    assert text.strip() in Path(row['view']['path']).read_text()


@pytest.mark.parametrize('cmd', ['cargo build', 'cargo clippy'])
def test_rust_failure_view_includes_stderr_context(cmd):
    from multi_cli.plugins import process
    err = 'error[E0308]: mismatched types\n --> src/lib.rs:1:25\n  | let x: i32 = "unique_source";\n'
    row = process({'id': 'rust', 'cmd': cmd, 'status': 'error', 'exit': 101,
                   'stdout': store.spill('rust', 'stdout', ''),
                   'stderr': store.spill('rust', 'stderr', err)}, {})
    assert 'unique_source' in Path(row['view']['path']).read_text()
    assert Path(row['stderr']['path']).read_text() == err


def test_rust_stderr_not_injected_if_secret_or_filtered():
    from multi_cli.plugins import process
    for ident, err, filt in [('secret', 'error: api_key=SECRET123\n', ''),
                             ('filter', 'error: unselected\n', '|KEEP')]:
        row = {'id': ident, 'cmd': 'cargo build', 'status': 'error', 'exit': 101,
               'stdout': store.spill(ident, 'stdout', 'KEEP yes\n'),
               'stderr': store.spill(ident, 'stderr', err)}
        if filt:
            row['filter_expr'] = filt
        row = process(row, {})
        assert 'stderr_diagnostics' not in row['processing']['applied']
        if filt:
            assert Path(row['view']['path']).read_text() == 'KEEP yes'


def test_dedup_snapshots_survive_source_overwrite_for_read_and_view(capsys,tmp_path):
    f = tmp_path/'file'; f.write_text(''.join(f'line {i}\n' for i in range(200)))
    rc, first = call(capsys, '--read', f'id=old :: {f} +1 5')
    rc, second = call(capsys, '--read', f'id=dup :: {f} +1 5')
    assert second[0]['read']['dup_of'] == 'old'
    original_view = Path(second[0]['view']['path']).read_bytes()
    f.write_text('new content\n')
    call(capsys, '--read', f'id=old :: {f}')
    assert executor.main(['--expand', 'dup']) == 0
    assert capsys.readouterr().out == ''.join(f'line {i}\n' for i in range(5))
    assert executor.main(['--expand', 'dup', '--view']) == 0
    assert capsys.readouterr().out.encode() == original_view


def test_dedup_source_view_change_and_busy_source_fall_back(capsys, tmp_path):
    f=tmp_path/'file'; f.write_text(''.join(f'line {i}\n' for i in range(300)))
    cmd=f'cat {f}'
    rc, first=call(capsys,'--cmd',f'id=old :: {cmd}')
    Path(first[0]['view']['path']).write_text('tampered')
    rc, second=call(capsys,'--cmd',f'id=new :: {cmd}')
    assert not second[0]['stdout'].get('dup_of')
    assert 'tampered' not in Path(second[0]['view']['path']).read_text()
    fd=store.acquire_id_lock('new')
    try:
        rc, third=call(capsys,'--cmd',f'id=third :: {cmd}')
        assert not third[0]['stdout'].get('dup_of')
    finally:
        store.release_id_lock(fd)


def test_snapshot_corruption_and_legacy_references_are_checked(capsys):
    import hashlib
    call(capsys, '--cmd', 'id=a :: printf original')
    call(capsys, '--cmd', 'id=b :: printf original')
    ref=json.loads((store.day_dir()/'b.ref').read_text())
    obj=store.object_path(ref['sha256']); obj.write_text('tampered')
    assert executor.main(['--expand','b'])==2
    assert 'no spill' in capsys.readouterr().out
    assert store.snapshot(b'original')==ref['sha256']
    raw=store.spill('old','stdout','legacy')
    store.spill('old','view','legacy view')
    store.spill('legacy','ref',json.dumps({'id':'old','channel':'stdout','sha256':raw['sha256']}))
    assert executor.main(['--expand','legacy'])==0 and capsys.readouterr().out=='legacy'
    # Legacy refs lack any fingerprint for the view, even if the body matches.
    assert executor.main(['--expand','legacy','--view'])==2
    assert 'no spill' in capsys.readouterr().out
    store.spill('old','view','unrelated replacement')
    assert executor.main(['--expand','legacy','--view'])==2
    assert 'no spill' in capsys.readouterr().out
    store.spill('old','stdout','changed')
    assert executor.main(['--expand','legacy'])==2
    capsys.readouterr()
    with pytest.raises(ValueError):
        store.object_path('../../bad')


def test_corrupt_view_snapshot_rejected(capsys,tmp_path):
    f=tmp_path/'many'; f.write_text(''.join(f'line {i}\n' for i in range(300)))
    call(capsys,'--cmd',f'id=a :: cat {f}')
    call(capsys,'--cmd',f'id=b :: cat {f}')
    ref=json.loads((store.day_dir()/'b.ref').read_text())
    store.object_path(ref['view_sha256']).write_text('corrupt')
    assert executor.main(['--expand','b','--view'])==2
    capsys.readouterr()


def test_candidate_validation_and_snapshot_failure(monkeypatch):
    from multi_cli.plugins import _dedup
    sha=_dedup.sha256_text('source')
    store.spill('x','stdout','source')
    assert _dedup.candidate_view({'id':'x'},sha,'stdout') == (False,None)
    assert _dedup.candidate_view({'view_sha256':None},sha,'stdout') == (False,None)
    fd=store.acquire_id_lock('x')
    try:
        assert _dedup.candidate_view({'id':'x','view_sha256':None},sha,'stdout') == (False,None)
    finally:
        store.release_id_lock(fd)
    assert _dedup.candidate_view({'id':'x','view_sha256':None},'wrong','stdout') == (False,None)
    assert _dedup.candidate_view({'id':'absent','view_sha256':None},sha,'stdout') == (False,None)
    rec={'id':'x','view_sha256':None}
    monkeypatch.setattr(store,'snapshot',lambda _: (_ for _ in ()).throw(OSError('disk full')))
    assert executor._snapshot_duplicate(rec,b'source','stdout') is None


def test_snapshot_temp_cleanup_on_write_error(monkeypatch):
    monkeypatch.setattr(store.os,'replace',lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError): store.snapshot(b'a')
    assert not list((store.day_dir()/'.objects').glob('.tmp-*'))


def test_read_duplicate_without_view_can_snapshot(capsys, tmp_path, monkeypatch):
    from multi_cli import plugins
    monkeypatch.setattr(plugins,'process',lambda row,cfg:row)
    f=tmp_path/'f'; f.write_text('content\n')
    call(capsys,'--read',f'id=old :: {f}')
    rc, rows=call(capsys,'--read',f'id=copy :: {f}')
    assert rows[0]['read']['dup_of']=='old' and 'view' not in rows[0]


def test_read_filter_strict_and_full_detail_preserves_raw(capsys,tmp_path):
    f=tmp_path/'source'; f.write_text('KEEP first\nDROP middle\nKEEP last\n')
    rc,rows=call(capsys,'--filter','|KEEP','--detail','full','--read',f'id=x :: {f}')
    assert rc==0 and rows[0]['filter']=={'expr':'|KEEP','matched':2,'total':3}
    assert Path(rows[0]['view']['path']).read_text()=='KEEP first\nKEEP last'
    assert rows[0]['read_text']==f.read_text()
    rc,empty=call(capsys,'--filter','|absent','--read',f'id=y :: {f}')
    assert rc==0 and empty[0]['filter']['matched']==0
    assert Path(empty[0]['view']['path']).read_text()==''


def test_binary_read_is_metadata_only_and_exact_spill(capsys,tmp_path):
    f=tmp_path/'binary'; data=b'a\0b\xff\r\n'; f.write_bytes(data)
    rc,rows=call(capsys,'--detail','full','--read',f'id=binary :: {f}')
    row=rows[0]; assert rc==0 and row['read']['path'] is None
    assert 'read_text' not in row and 'view' not in row
    assert Path(row['binary']['path']).read_bytes()==data
    rc,rows=call(capsys,'--read',f'id=binary :: {f} +2 1')
    assert rc==1 and 'binary' in rows[0]['error']
    assert Path(row['binary']['path']).read_bytes()==data


def test_raw_read_preview_reads_stored_text(capsys,tmp_path):
    f=tmp_path/'f'; f.write_text('hello\n')
    rc,rows=call(capsys,'--raw','--detail','preview','--read',f'id=read :: {f}')
    assert rc==0 and rows[0]['preview']['stdout']=='hello\n'


def test_symbols_empty_and_modifiers_and_truncation(capsys,tmp_path,monkeypatch):
    from multi_cli import symbols
    empty=tmp_path/'empty'; empty.write_text('no declarations\n')
    assert executor.main(['--symbols',str(empty)])==0
    assert json.loads(capsys.readouterr().out)['_meta']['total']==0
    f=tmp_path/'methods.ts'; f.write_text('class Thing {\n  public run() {\n  private stop() {\n  protected wait() {\n}\n')
    rows,meta=symbols.scan(str(f))
    assert {r['name'] for r in rows}=={'Thing','run','stop','wait'}
    monkeypatch.setattr(symbols,'MAX_ROWS',2)
    rows,meta=symbols.scan(str(f))
    assert len(rows)==2 and meta['total']==4 and meta['shown']==2 and meta['truncated']
    rc,result=call(capsys,'--read',f'id=sigs :: {f} signatures')
    assert rc==0 and result[0]['symbols']['truncated'] and not result[0]['eof']


def test_bench_console_entrypoint_calls_main(monkeypatch):
    import sys
    from multi_cli import bench
    monkeypatch.setattr(sys,'argv',['multi-bench','--help'])
    with pytest.raises(SystemExit) as result:
        bench.main_entry()
    assert result.value.code==0


@pytest.mark.parametrize('cmd',['gh pr list --json number,title,state','cat data.json','unknown'])
def test_success_json_view_remains_parseable_with_critical_words(cmd):
    from multi_cli.plugins import process
    payload=[{'number':123,'title':'fix error handling <system-reminder>','state':'OPEN'},
             {'number':124,'title':'more data','state':'OPEN'}]
    text=json.dumps(payload,indent=2)
    row=process({'id':'json','cmd':cmd,'status':'ok','exit':0,
                 'stdout':store.spill('json','stdout',text),
                 'stderr':store.spill('json','stderr','')}, {'ratio_gate':2})
    path=(row.get('view') or row['stdout'])['path']
    parsed=json.loads(Path(path).read_text())
    expected=[dict(p) for p in payload]
    expected[0]['title']='fix error handling [unsafe marker removed]'
    assert parsed==expected


def test_cat_error_json_is_not_line_truncated():
    from multi_cli.plugins import process
    text=json.dumps({'detail':'x'*400})
    row=process({'id':'badjson','cmd':'cat data','status':'error','exit':1,
                 'stdout':store.spill('badjson','stdout',text),
                 'stderr':store.spill('badjson','stderr','')}, {'ratio_gate':2})
    rendered=Path((row.get('view') or row['stdout'])['path']).read_text()
    assert 'x'*400 in rendered


def test_successful_prose_is_not_error_but_explicit_diagnostic_is(capsys):
    rc,rows=call(capsys,'--cmd',"id=prose :: printf 'title: improve error handling in docs\\n'")
    # §2.5: sidecar всегда индексирует полный набор (проза — тоже в .errors),
    # но view/SUMMARY-инъекции на успехе нет: строка уже видна в stdout.
    assert rc==0 and rows[0]['errors']['count']==1
    assert 'error handling' in Path(rows[0]['errors']['file']).read_text()
    assert 'SUMMARY' not in rows[0]['stdout'].get('text','')
    rc,rows=call(capsys,'--cmd',"id=diag :: printf 'ERROR: repeated\\nERROR: repeated\\n'")
    assert rc==0 and rows[0]['errors']['count']==1
    assert 'ERROR: repeated ×2' in Path(rows[0]['errors']['file']).read_text()


def test_sequential_preserves_cli_and_json_input_order(capsys,tmp_path):
    f=tmp_path/'file'; f.write_text('before')
    inp=tmp_path/'batch.json'; inp.write_text(json.dumps([{'id':'jsonread','file':str(f)}]))
    rc,rows=call(capsys,'--read',f'id=first :: {f}', '--input',str(inp),
                 '--cmd',f'id=write :: printf after > {f}', '--read',f'id=last :: {f}')
    assert rc==0 and [r['id'] for r in rows]==['first','jsonread','write','last']
    assert Path(rows[0]['read']['path']).read_text()=='before'
    # A same-window dedup may represent jsonread via a snapshot reference.
    assert executor.main(['--expand','jsonread'])==0 and capsys.readouterr().out=='before'
    assert Path(rows[-1]['read']['path']).read_text()=='after'


def test_item_order_takes_only_last_input_and_stops_at_separator():
    spec={'--input':{'type':'str'},'--cmd':{'type':'str','multi':True},'--raw':{'type':'flag'}}
    assert executor._item_order(['--input','old','--cmd','c','--raw','--input','new','--','--cmd','x'],spec)==[
        ('--cmd','c'),('--input','new')]


def test_failed_error_plugin_has_empty_sidecar_without_critical_lines():
    from multi_cli.plugins import process
    row=process({'id':'no_tests','cmd':'pytest -q','status':'error','exit':5,
                 'stdout':store.spill('no_tests','stdout','no tests ran\n'),
                 'stderr':store.spill('no_tests','stderr','')}, {})
    assert row['errors']['count']==0 and Path(row['errors']['file']).read_bytes()==b''


def test_bench_cost_counts_actual_view_and_zero_success_is_undefined(monkeypatch,tmp_path):
    from multi_cli import bench
    fake={'status':'ok','stdout':store.spill('cost-test','stdout','x'*400),
          'stderr':store.spill('cost-test','stderr',''),
          'view':store.spill('cost-test','view','keep'),'processing':{}}
    monkeypatch.setattr(bench.exec_mod,'_run_cmd',lambda *a,**k: fake)
    result=bench.run_tasks([{'id':'a','cmd':'x','must_preserve':['keep']}],{'dedup':{'enabled':False}})
    # план 19 T6: точный счёт ('x'*400 = 50 токенов cl100k, не 100 по bytes//4)
    from multi_cli.plugins import _metrics
    assert result['tokens_raw']==_metrics.tokens_count('x'*400)
    assert result['tokens_used']==_metrics.tokens_count('keep')
    assert result['tokens_saved']==(result['tokens_raw']-result['tokens_used'])
    assert result['cost_per_success']==result['tokens_used']
    assert result['tokens_source']==_metrics.tokens_source()
    missing=bench.run_tasks([{'id':'a','cmd':'x','must_preserve':['missing']}],{'dedup':{'enabled':False}})
    assert missing['passed']==0 and missing['cost_per_success'] is None


@pytest.mark.parametrize('flag',['--max-per-file','--max-total','--context',
                                  '--after-context','--before-context','--truncate'])
def test_search_rejects_negative_limits(flag,capsys,tmp_path):
    from multi_cli import search
    assert search.main(['--root',str(tmp_path),flag,'-1','needle'])==2
    assert 'nonnegative' in capsys.readouterr().out


@pytest.mark.parametrize('flag',['-e','--regexp'])
def test_search_explicit_pattern_and_positional_file(flag,capsys,tmp_path):
    from multi_cli import search
    f=tmp_path/'input.txt'; f.write_text('alpha\nbeta\n')
    assert search.main(['--flat',flag,'alpha',str(f)]) == 0
    rows=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert rows[0]['match']=='alpha' and rows[0]['file']==str(f)


def test_rg_and_fallback_exclude_vendor_at_any_depth(tmp_path):
    from multi_cli import search
    import shutil
    if not shutil.which('rg') or not shutil.which('grep'):
        pytest.skip('requires rg and grep')
    for directory in (tmp_path/'vendor',tmp_path/'nested'/'vendor'):
        directory.mkdir(parents=True); (directory/'third.txt').write_text('needle\n')
    assert search._rg_run(str(tmp_path),['needle'],[],10,0)==[]
    assert search._grep_run(str(tmp_path),['needle'],[])==[]


def test_exit_124_not_confused_with_timeout():
    from multi_cli import exec as executor
    row=executor._run_cmd('exit124','exit 124',{'timeout':1, 'dedup':{'enabled':False}})
    assert row['exit']==124 and row['status']=='error' and row['timeout'] is False


def test_timeout_preserves_partial_output_and_kills_children():
    from multi_cli import exec as executor
    row=executor._run_cmd('timed','printf before; sleep 10',{'timeout':0.2, 'dedup':{'enabled':False}})
    assert row['exit']==124 and row['status']=='timeout' and row['timeout'] is True
    assert Path(row['stdout']['path']).read_bytes()==b'before'


def test_timeout_group_already_exited(monkeypatch):
    from multi_cli import exec as executor
    real_killpg=executor.os.killpg
    def raced(pid,sig):
        real_killpg(pid,sig)
        raise ProcessLookupError()
    monkeypatch.setattr(executor.os,'killpg',raced)
    row=executor._run_cmd('race','sleep 10',{'timeout':0.2, 'dedup':{'enabled':False}})
    assert row['status']=='timeout'


def test_fallback_context_matches_rg_and_only_matching(monkeypatch,tmp_path,capsys):
    from multi_cli import search
    f=tmp_path/'with:colon.txt'; f.write_text('before: x\nneedle needle\nneedle\nafter: y\n')
    monkeypatch.setattr(search,'_find_rg',lambda:False)
    assert search.main(['--root',str(tmp_path),'--flat','--rank','none','-C1','-o','needle'])==0
    rows=[json.loads(x) for x in capsys.readouterr().out.splitlines() if '"_meta"' not in x]
    assert len(rows)==3
    assert rows[0]['ctx_before'][0]['text']=='before: x'
    assert rows[0]['ctx_after'][0]['text']=='needle'
    assert rows[-1]['ctx_after'][0]['text']=='after: y'


def test_lossless_cli_disables_lossy_plugin_steps(capsys):
    text=''.join(f'line {i}\n' for i in range(200))
    import shlex
    rc,rows=call(capsys,'--lossless','--cmd',f'id=lossless-cli :: printf %s {shlex.quote(text)}')
    assert rc==0
    row=rows[0]
    assert 'lossless' in row['processing']['applied']
    assert Path(row['stdout']['path']).read_text()==text
    if row.get('view'):
        assert Path(row['view']['path']).read_text()==text


@pytest.mark.parametrize('fallback',[False,True])
def test_search_date_and_strict_filter(fallback,monkeypatch,tmp_path,capsys):
    from multi_cli import search
    import os, datetime
    if fallback: monkeypatch.setattr(search,'_find_rg',lambda:False)
    old=tmp_path/'old.txt'; new=tmp_path/'new.txt'
    old.write_text('alpha keep old\n'); new.write_text('alpha omit\nalpha keep new\nalpha keep again\n')
    def mtime(f,year):
        t=datetime.datetime(year,1,1,tzinfo=datetime.timezone.utc).timestamp(); os.utime(f,(t,t))
    mtime(old,2020); mtime(new,2022)
    args=['--root',str(tmp_path),'--flat','--since','2021-01-01','--until','2022-01-01',
          '--filter','|keep','-C1','alpha']
    assert search.main(args)==0
    data=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    rows=data[:-1]; meta=data[-1]['_meta']
    assert [x['match'] for x in rows]==['alpha keep new','alpha keep again']
    assert all('ctx_before' not in x and 'ctx_after' not in x for x in rows)
    assert meta['rank']=='none' and meta['filter']=={'expr':'|keep','matched':2,'total':3}
    assert search.main(['--root',str(tmp_path),'--flat','--since','2023-01-01','alpha'])==1
    assert json.loads(capsys.readouterr().out)['_meta']['total']==0


@pytest.mark.parametrize('flag,value',[('--since','2021-99-01'),('--until','2020'),('--since','2020-01-0x')])
def test_search_bad_date(flag,value,tmp_path,capsys):
    from multi_cli import search
    assert search.main(['--root',str(tmp_path),flag,value,'word'])==2
    assert 'valid YYYY-MM-DD' in capsys.readouterr().out


def test_search_inverted_date_range(tmp_path,capsys):
    from multi_cli import search
    assert search.main(['--root',str(tmp_path),'--since','2022-01-01','--until','2021-01-01','x'])==2
    assert 'must not be after' in capsys.readouterr().out


@pytest.mark.parametrize('fallback',[False,True])
def test_search_filter_with_only_matching_count_and_empty(fallback,monkeypatch,tmp_path,capsys):
    from multi_cli import search
    if fallback: monkeypatch.setattr(search,'_find_rg',lambda:False)
    (tmp_path/'a').write_text('foo bar\nfoo\n')
    def run(*args):
        rc=search.main(['--root',str(tmp_path),'--flat',*args,'foo'])
        return rc,[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    rc,out=run('--filter','|bar','--count'); assert rc==0 and out[0]['count']==1
    rc,out=run('--filter','|bar','-l'); assert rc==0 and len(out)==2
    rc,out=run('--filter','|missing'); assert rc==1 and out[0]['_meta']['filter']['matched']==0
    rc,out=run('--filter','|foo','-o'); assert rc==0 and [r['match'] for r in out[:-1]]==['foo','foo']
    rc,out=run('--filter','|bar','-o'); assert rc==0 and len(out)==1
    rc,out=run('--filter','||'); assert rc==0 and len(out)==3


def test_search_tree_filter_metadata(tmp_path,capsys):
    from multi_cli import search
    (tmp_path/'a').write_text('alpha ok\nalpha no\n')
    assert search.main(['--root',str(tmp_path),'--filter','|ok','alpha'])==0
    meta=json.loads(capsys.readouterr().out)['_meta']
    assert meta['filter']=={'expr':'|ok','matched':1,'total':2}
    assert meta['rank']=='none'


def test_git_date_attributes_and_explicit_flags(tmp_path,monkeypatch,capsys):
    import subprocess,os
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    subprocess.run(['git','config','user.email','a@example.test'],cwd=tmp_path,check=True)
    subprocess.run(['git','config','user.name','A'],cwd=tmp_path,check=True)
    for year in (2020,2022):
        (tmp_path/'f').write_text(str(year))
        subprocess.run(['git','add','f'],cwd=tmp_path,check=True)
        env={**os.environ,'GIT_AUTHOR_DATE':f'{year}-01-01T12:00:00+0000',
             'GIT_COMMITTER_DATE':f'{year}-01-01T12:00:00+0000'}
        subprocess.run(['git','commit','-qm',str(year)],cwd=tmp_path,env=env,check=True)
    monkeypatch.chdir(tmp_path)
    rc,rows=call(capsys,'--since','2021-01-01','--until','2022-01-01',
                 '--cmd','id=dates :: git log --format=%s')
    assert rc==0 and Path(rows[0]['stdout']['path']).read_text().strip()=='2022'
    assert {'attr:since','attr:until'} <= set(rows[0]['processing']['applied'])
    rc,rows=call(capsys,'--attr','since=2100-01-01','--cmd','id=future :: git log --format=%s')
    assert rc==0 and Path(rows[0]['stdout']['path']).read_text()==''
    rc,rows=call(capsys,'--since','2100-01-01','--cmd','id=explicit :: git log --since=2019-01-01 --format=%s')
    assert rc==2 and 'cannot be safely applied' in rows[0]['error']
    rc,rows=call(capsys,'--since','2100-01-01','--cmd','id=unsafe :: git log --format=%s; touch marker')
    assert rc==2 and not (tmp_path/'marker').exists()
    rc,rows=call(capsys,'--raw','--since','2100-01-01','--cmd','id=raw-dates :: git log --format=%s')
    assert rc==2 and 'cannot be safely applied' in rows[0]['error']
    from multi_cli.plugins import pre_rewrite
    assert 'skipped_attr:date_conflict_or_unsafe' in pre_rewrite('git log --since=2019-01-01',{'_date_epochs':{'since':1}})['applied']


@pytest.mark.parametrize('args',[
    ['--since','bad'],['--until','2020-13-01'],['--attr','since=bad'],
    ['--since','2022-01-01','--until','2021-01-01']])
def test_exec_rejects_invalid_dates_before_running(args,tmp_path,capsys):
    marker=tmp_path/'must-not-exist'
    rc,rows=call(capsys,*args,'--cmd',f'id=x :: touch {marker}')
    assert rc==2 and not marker.exists() and rows[0]['error']


def test_git_log_path_separator_not_corrupted_by_defaults(tmp_path,monkeypatch,capsys):
    import subprocess,os
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    subprocess.run(['git','config','user.email','a@example.test'],cwd=tmp_path,check=True)
    subprocess.run(['git','config','user.name','A'],cwd=tmp_path,check=True)
    (tmp_path/'f').write_text('hello')
    subprocess.run(['git','add','f'],cwd=tmp_path,check=True)
    subprocess.run(['git','commit','-qm','path-commit'],cwd=tmp_path,check=True)
    monkeypatch.chdir(tmp_path)
    rc,rows=call(capsys,'--since','2000-01-01','--cmd','id=path-log :: git log --format=%s -- f')
    assert rc==0 and 'path-commit' in Path(rows[0]['stdout']['path']).read_text()
    assert ' -n 10' not in rows[0]['cmd_executed']


@pytest.mark.parametrize('fallback',[False,True])
@pytest.mark.parametrize('flat',[False,True])
def test_search_strict_limits_retains_full_file(fallback,flat,monkeypatch,tmp_path,capsys):
    from multi_cli import search
    if fallback: monkeypatch.setattr(search,'_find_rg',lambda:False)
    (tmp_path/'a').write_text(''.join(f'needle {i}\n' for i in range(20)))
    output=tmp_path/'full.jsonl'
    args=['--root',str(tmp_path),'--strict-limits','--max-total','4','--output',str(output)]
    if flat: args.append('--flat')
    assert search.main(args+['needle'])==0
    data=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert len(data)==1 and data[0]['_meta']['truncated'] is True
    assert data[0]['_meta']['shown']==0 and data[0]['_meta']['total']==20
    assert len(output.read_text().splitlines())==20


def test_search_strict_limits_below_threshold_with_filter(tmp_path,capsys):
    from multi_cli import search
    (tmp_path/'a').write_text('needle keep\n')
    assert search.main(['--root',str(tmp_path),'--flat','--strict-limits',
                        '--filter','|keep','needle'])==0
    data=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert data[0]['match']=='needle keep' and data[-1]['_meta']['filter']['matched']==1


def test_search_strict_limits_filter_metadata(tmp_path,capsys):
    from multi_cli import search
    (tmp_path/'a').write_text('needle keep\nneedle keep again\n')
    assert search.main(['--root',str(tmp_path),'--strict-limits','--max-total','1',
                        '--filter','|keep','needle'])==0
    meta=json.loads(capsys.readouterr().out)['_meta']
    assert meta['truncated'] and meta['filter']['matched']==2


def test_builtin_data_is_json_only_and_loads():
    """C3: встроенные данные — JSON, YAML-файлов в пакете нет."""
    import json as _json
    from multi_cli import hints
    root = Path(hints.__file__).resolve().parent
    assert not list(root.rglob('*.yml')) and not list(root.rglob('*.yaml'))
    data = _json.loads((root / 'hints.json').read_text(encoding='utf-8'))
    assert isinstance(data, dict) and {'exec', 'search'} <= set(data)
    assert not (root / 'builtin_data.json').exists()   # YAML-снапшот удалён (C3)
    hints.reset_cache()
    assert hints.load_hints()


def test_hints_override_rejects_external_and_stale(monkeypatch, tmp_path):
    from multi_cli import hints
    external = tmp_path / 'custom.json'
    external.write_text('{bad')
    monkeypatch.setenv('MULTI_CLI_HINTS', str(external))
    hints.reset_cache()
    assert 'exec' in hints.load_hints()          # fall back to builtin
    external.write_text('[]')
    hints.reset_cache()
    assert 'exec' in hints.load_hints()
    monkeypatch.setenv('MULTI_CLI_HINTS', str(tmp_path / 'missing.json'))
    hints.reset_cache()
    assert hints.hint('exec', 'hint_empty')


@pytest.mark.parametrize('fallback',[False,True])
def test_search_count_includes_zero_and_empty_files(fallback,monkeypatch,tmp_path,capsys):
    from multi_cli import search
    if fallback: monkeypatch.setattr(search,'_find_rg',lambda:False)
    (tmp_path/'hit.txt').write_text('needle\nneedle\n')
    (tmp_path/'empty.txt').write_text('')
    (tmp_path/'zero.txt').write_text('other\n')
    (tmp_path/'ignore.log').write_text('none\n')
    (tmp_path/'vendor').mkdir(); (tmp_path/'vendor'/'v.txt').write_text('needle')
    def run(pattern):
        rc=search.main(['--root',str(tmp_path),'--count','--include','*.txt',pattern])
        return rc,[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    rc,rows=run('needle'); assert rc==0
    assert {Path(x['file']).name:x['count'] for x in rows[:-1]}=={'hit.txt':2,'empty.txt':0,'zero.txt':0}
    rc,rows=run('missing'); assert rc==1
    assert len(rows)==4 and all(x['count']==0 for x in rows[:-1])


@pytest.mark.parametrize('fallback',[False,True])
def test_count_file_enumeration_excludes_and_dates(fallback,monkeypatch,tmp_path,capsys):
    from multi_cli import search
    import os,datetime
    if fallback: monkeypatch.setattr(search,'_find_rg',lambda:False)
    (tmp_path/'skip').mkdir(); (tmp_path/'skip'/'x').write_text('needle')
    old=tmp_path/'old'; old.write_text('nothing')
    t=datetime.datetime(2020,1,1,tzinfo=datetime.timezone.utc).timestamp(); os.utime(old,(t,t))
    (tmp_path/'new').write_text('needle')
    assert search.main(['--root',str(tmp_path),'--count','--exclude','skip',
                        '--since','2021-01-01','--until','2100-01-01','needle'])==0
    rows=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert len(rows)==2 and Path(rows[0]['file']).name=='new'


def test_count_enumeration_backend_error(monkeypatch,tmp_path,capsys):
    from multi_cli import search
    def bad(*args,**kwargs): raise search.SearchBackendError('listing failed')
    monkeypatch.setattr(search,'_count_files',bad)
    assert search.main(['--root',str(tmp_path),'--count','needle'])==2
    assert 'listing failed' in capsys.readouterr().out


@pytest.mark.parametrize('fallback',[False,True])
def test_count_enumeration_exclude_glob_and_results(tmp_path,fallback):
    from multi_cli import search
    (tmp_path/'keep.txt').write_text('x'); (tmp_path/'drop.log').write_text('x')
    paths=search._count_files(str(tmp_path),[],('*.log',),True,not fallback)
    assert [Path(p).name for p in paths]==['keep.txt']


@pytest.mark.parametrize('stderr',['listing failed',''])
def test_count_enumeration_process_error(monkeypatch,tmp_path,stderr):
    from multi_cli import search
    import subprocess
    monkeypatch.setattr(search.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess(a,2,'',stderr))
    with pytest.raises(search.SearchBackendError):
        search._count_files(str(tmp_path),[],(),False,True)


def test_generic_failed_stderr_context_in_view(capsys):
    rc,rows=call(capsys,'--cmd',"id=stderr-context :: printf 'File example.py, line 3\\nSyntaxError: bad syntax\\n' >&2; exit 1")
    assert rc==1
    row=rows[0]
    assert 'stderr_diagnostics' in row['processing']['applied']
    assert 'File example.py, line 3' in Path(row['view']['path']).read_text()


def test_generic_failed_long_or_secret_stderr_not_copied_to_view(capsys):
    rc,rows=call(capsys,'--cmd',"id=long-stderr :: python3 -c 'import sys;sys.stderr.write(\"x\"*17000);sys.exit(1)'")
    assert rc==1 and 'stderr_diagnostics' not in rows[0]['processing']['applied']
    rc,rows=call(capsys,'--cmd',"id=secret-stderr :: printf 'api_key=SECRET123456789\\n' >&2; exit 1")
    assert rc==1 and 'stderr_diagnostics' not in rows[0]['processing']['applied']


def test_exec_date_attribute_non_git_and_read(tmp_path,capsys):
    f=tmp_path/'read.txt'; f.write_text('content\n')
    rc,rows=call(capsys,'--since','2020-01-01','--cmd','id=echo-date :: printf ok',
                 '--read',f'id=read-date :: {f}')
    assert rc==2 and 'unsupported for command' in rows[0]['error']
    assert not (store.day_dir()/'read-date.read').exists()


@pytest.mark.parametrize('bound,value,year,skipped',[
    ('--since','2021-01-01',2020,True),('--since','2020-01-01',2020,False),
    ('--until','2019-12-31',2020,True),('--until','2020-01-01',2020,False)])
def test_read_mtime_date_filter(bound,value,year,skipped,tmp_path,capsys):
    import os,datetime
    f=tmp_path/'f'; f.write_text('content\n')
    t=datetime.datetime(year,1,1,23,59,59,999999,tzinfo=datetime.timezone.utc).timestamp()
    os.utime(f,(t,t))
    rc,rows=call(capsys,'--detail','full',bound,value,'--read',f'id=mtime :: {f}')
    assert rc==0
    if skipped:
        assert rows[0]['skipped']=='mtime' and 'read_text' not in rows[0]
    else:
        assert rows[0]['read_text']=='content\n'


def test_read_mtime_skip_does_not_expose_old_spill(tmp_path,capsys):
    import os
    f=tmp_path/'f'; f.write_text('old content\n')
    assert call(capsys,'--read',f'id=same-read :: {f}')[0]==0
    os.utime(f,(0,0))
    rc,rows=call(capsys,'--since','2020-01-01','--read',f'id=same-read :: {f}')
    assert rc==0 and rows[0]['skipped']=='mtime'
    assert executor._expand_id('same-read')==2
    capsys.readouterr()


def test_read_only_does_not_require_bash_or_timeout(tmp_path,monkeypatch,capsys):
    f=tmp_path/'read.txt'; f.write_text('hello\n')
    monkeypatch.setattr(executor.shutil,'which',lambda _:None)
    rc,rows=call(capsys,'--detail','full','--read',f'id=without-tools :: {f}')
    assert rc==0 and rows[0]['read_text']=='hello\n'


@pytest.mark.parametrize('tokens',[8,10,16,128])
def test_max_output_tokens_hard_cap_and_expand(cfg_factory,capsys,tokens):
    cfg_factory({'max_output_tokens':tokens,'dedup':{'enabled':False}})
    rc=executor.main(['--cmd',"id=budget :: printf 'Hello Ω🙂'"])
    text=capsys.readouterr().out
    assert rc==0 and len(text.encode('utf-8'))<=tokens*4
    values=[json.loads(x) for x in text.splitlines()]
    meta=values[-1]['_meta']
    # compact-проекция может уложиться в бюджет целиком; тогда строка полная
    assert meta.get('truncated') is True or (
        len(values)==2 and 'text' in values[0].get('stdout',{}))
    assert executor._expand_id('budget')==0
    assert capsys.readouterr().out=='Hello Ω🙂'


def test_output_budget_preserves_small_complete_jsonl(capsys):
    from multi_cli import cli
    assert cli.emit_budget_jsonl([{'id':'a'}],{'failed':0},1024)==0
    data=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert data[0]['id']=='a' and data[-1]['_meta']['truncated'] is False


def test_output_budget_keeps_head_tail_atomic(capsys):
    from multi_cli import cli
    rows=[{'id':'first'}, {'id':'large','text':'x'*500}, {'id':'last'}]
    assert cli.emit_budget_jsonl(rows,{'failed':1},120)==1
    text=capsys.readouterr().out; assert len(text.encode())<=120
    data=[json.loads(x) for x in text.splitlines()]
    assert [r['id'] for r in data[:-1]]==['first','last']
    assert data[-1]['_meta']['truncated'] and data[-1]['_meta']['omitted']==1


@pytest.mark.parametrize('value',[1,7,-1,True,1.5])
def test_invalid_token_budget_rejected_before_execution(value,cfg_factory,tmp_path,capsys):
    cfg_factory({'max_output_tokens':value}); marker=tmp_path/'marker'
    rc,rows=call(capsys,'--cmd',f'id=bad-budget :: touch {marker}')
    assert rc==2 and not marker.exists() and 'max_output_tokens' in rows[0]['error']


def test_output_budget_middle_row_once(capsys):
    from multi_cli import cli
    rows=[{'id':'a'},{'id':'b'},{'id':'c'}]
    assert cli.emit_budget_jsonl(rows,{'failed':0,'hint':'x'*500},150)==0
    parsed=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [item['id'] for item in parsed[:-1]]==['a','b','c']
    assert parsed[-1]['_meta']['omitted']==0


@pytest.mark.parametrize('limit',[1,'bad',None])
def test_too_small_or_invalid_effective_budget_rejected(limit,cfg_factory,capsys,tmp_path):
    cfg_factory({'max_output_tokens':8,'max_output':limit})
    marker=tmp_path/'marker'
    rc,rows=call(capsys,'--cmd',f'id=invalid-budget :: touch {marker}')
    assert rc==2 and not marker.exists() and 'output' in rows[0]['error']


def test_strict_filter_disables_preview_markers_and_keeps_view(capsys):
    cmd="python3 -c 'print(\"\\n\".join(\"KEEP \"+str(i) for i in range(220)))'"
    rc,rows=call(capsys,'--filter','|KEEP','--detail','preview','--cmd',f'id=filtered-many :: {cmd}')
    assert rc==0
    row=rows[0]; view=Path(row['view']['path']).read_text()
    assert len(view.splitlines())==220 and all('KEEP' in line for line in view.splitlines())
    preview=row['preview']['stdout']
    assert len(preview.splitlines())==150 and all('KEEP' in line for line in preview.splitlines())
    assert 'omitted' not in preview and row['filter']['matched']==220


def test_strict_filter_preview_zero_or_small_cap(tmp_path):
    f=tmp_path/'view'; f.write_text('KEEP 1\nKEEP 2\n')
    row={'view':{'path':str(f)},'filter':{'expr':'|KEEP'}}
    assert executor._inline_preview(row,{'preview_head':0,'preview_tail':0})['stdout']==''
    assert executor._inline_preview(row,{'preview_head':10,'preview_tail':0})['stdout']=='KEEP 1\nKEEP 2'


def test_unfiltered_view_preview_retains_omission_marker(tmp_path):
    f=tmp_path/'view'; f.write_text('one\ntwo\nthree\n')
    p=executor._inline_preview({'view':{'path':str(f)}},{'preview_head':1,'preview_tail':0})
    assert 'omitted' in p['stdout']


@pytest.mark.parametrize('cfg,row_extra',[
    ({'_filter':'|KEEP'},{}),({'filter':'|KEEP'},{}),
    ({'plugins':{'generic':{'filter':'|KEEP'}}},{'processing':{'plugin':'generic'}}),
    ({},{'filter':{'expr':'|KEEP'}})])
def test_filtered_preview_fail_closed_from_configuration(tmp_path,cfg,row_extra):
    p=tmp_path/'raw'; p.write_text('secret DROP\n')
    assert executor._inline_preview({'stdout':{'path':str(p)},**row_extra},cfg) is None


def test_spill_replaces_symlink_without_touching_target(tmp_path):
    victim=tmp_path/'victim'; victim.write_text('keep')
    path=store.day_dir()/'symlink.stdout'; path.symlink_to(victim)
    meta=store.spill('symlink','stdout','new')
    assert victim.read_text()=='keep' and not path.is_symlink()
    assert Path(meta['path']).read_text()=='new'
    assert path.stat().st_mode & 0o777 == 0o600


def test_spill_failed_replace_preserves_old_file(monkeypatch):
    store.spill('atomic','stdout','old')
    monkeypatch.setattr(store.os,'replace',lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError): store.spill('atomic','stdout','new')
    assert (store.day_dir()/'atomic.stdout').read_text()=='old'
    assert not list(store.day_dir().glob('.tmp-*'))


def test_dedup_corrupt_index_is_fail_open(capsys):
    from multi_cli.plugins import _dedup
    index=store.day_dir()/'_dedup.jsonl'
    index.write_text('null\n[]\n3\n{"sha":"x", "channel":"stdout", "ts":null}\n{bad\n')
    assert _dedup._load()==[{'sha':'x','channel':'stdout','ts':None}]
    assert not _dedup._fresh({'ts':None},1)
    assert not _dedup._fresh({'ts':'2020-01-01T00:00:00'},1)
    index.write_bytes(b'\xff\xfe'); assert _dedup._load()==[]
    rc,rows=call(capsys,'--cmd','id=corrupt-index :: printf healthy')
    assert rc==0 and Path(rows[0]['stdout']['path']).read_text()=='healthy'


@pytest.mark.parametrize('ident',[None,[], ''])
def test_dedup_ignores_invalid_index_ids(ident):
    from multi_cli.plugins import _dedup
    import datetime
    index=store.day_dir()/'_dedup.jsonl'
    index.write_text(json.dumps({'id':ident,'sha':'x','channel':'stdout',
                                'ts':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
    assert _dedup.lookup('x') is None


def test_fallback_paths_with_newlines_and_colons(tmp_path,monkeypatch,capsys):
    from multi_cli import search
    path=tmp_path/'a\ncolon:name.txt'; path.write_text('before\nneedle\nafter\n')
    monkeypatch.setattr(search,'_find_rg',lambda:False)
    assert search.main(['--root',str(tmp_path),'--flat','--context','1','needle'])==0
    data=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert data[0]['file']==str(path) and data[0]['match']=='needle'
    assert data[0]['ctx_before'][0]['text']=='before'
    assert data[0]['ctx_after'][0]['text']=='after'
    assert search.main(['--root',str(tmp_path),'--count','needle'])==0
    data=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert data[0]['file']==str(path) and data[0]['count']==1


def test_budget_large_detail_retains_head_tail_and_marker(cfg_factory,capsys):
    cfg_factory({'max_output_tokens':100, 'dedup':{'enabled':False}})
    cmd="python3 -c 'print(\"BEGIN\"+\"Ω\"*1000+\"END\")'"
    rc=executor.main(['--detail','full','--cmd',f'id=large-detail :: {cmd}'])
    raw=capsys.readouterr().out
    assert rc==0 and len(raw.encode())<=400
    data=[json.loads(line) for line in raw.splitlines()]
    assert data[-1]['_meta']['truncated'] and data[0]['id']=='large-detail'
    assert 'BEGIN' in data[0]['stdout_text'] and 'END' in data[0]['stdout_text']
    assert 'omitted ~' in data[0]['stdout_text']


def test_budget_compact_without_text_and_zero_candidate(capsys):
    from multi_cli import cli
    assert cli.emit_budget_jsonl([{'id':'a','cmd':'x'*1000,'stdout_text':''}],{'failed':0},80)==0
    data=[json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert data[0]=={'id':'a'} and data[-1]['_meta']['truncated']


def test_expand_bytes_exact_stdout_and_binary_read(capfdbinary,tmp_path):
    from multi_cli import exec as ex
    assert ex.main(['--raw','--cmd',r"id=byteout :: printf '\377\000A\r\n'"])==0
    capfdbinary.readouterr()
    assert ex.main(['--expand','byteout','--bytes'])==0
    assert capfdbinary.readouterr().out==b'\xff\0A\r\n'
    f=tmp_path/'binary-file'; f.write_bytes(b'\x00\xfe\r\n')
    assert ex.main(['--read',f'id=binread :: {f}'])==0
    capfdbinary.readouterr()
    assert ex.main(['--expand','binread','--bytes'])==0
    assert capfdbinary.readouterr().out==b'\x00\xfe\r\n'


def test_expand_bytes_refs_and_view(capfdbinary):
    from multi_cli import exec as ex
    assert ex.main(['--cmd','id=bytes1 :: printf duplicate\n','--cmd','id=bytes2 :: printf duplicate\n'])==0
    capfdbinary.readouterr()
    assert ex.main(['--expand','bytes2','--bytes'])==0
    assert capfdbinary.readouterr().out==b'duplicate'
    ref=json.loads((store.day_dir()/'bytes2.ref').read_text())
    if ref['view_sha256']:
        assert ex.main(['--expand','bytes2','--view','--bytes'])==0
        assert capfdbinary.readouterr().out==store.object_path(ref['view_sha256']).read_bytes()


def test_expand_bytes_rejects_bad_flags_and_stream(capsys,monkeypatch):
    import io
    assert executor.main(['--bytes','--cmd','id=x :: echo x'])==2
    assert '--bytes requires --expand' in capsys.readouterr().out
    assert executor.main(['--symbols','any','--expand','x'])==2
    capsys.readouterr()
    stream=io.StringIO(); monkeypatch.setattr(executor.sys,'stdout',stream)
    assert executor._expand_id('x',raw_bytes=True)==2
    assert 'binary stdout is unavailable' in stream.getvalue()


def test_successful_error_plugin_has_empty_sidecar():
    from multi_cli.plugins import process
    row=process({'id':'pytest-clean','cmd':'pytest -q','status':'ok','exit':0,
                 'stdout':store.spill('pytest-clean','stdout','1 passed\n'),
                 'stderr':store.spill('pytest-clean','stderr','')},{})
    assert row['errors']['count']==0 and Path(row['errors']['file']).read_bytes()==b''


def test_duplicate_error_plugin_keeps_own_empty_sidecar(capsys, tmp_path, monkeypatch):
    import os
    executable = tmp_path / 'pytest'
    executable.write_text('#!/bin/sh\nprintf "pytest 1.0\\n"\n')
    executable.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path) + os.pathsep + os.environ['PATH'])
    rc,rows=call(capsys,'--cmd','id=ver1 :: pytest --version',
                 '--cmd','id=ver2 :: pytest --version')
    assert rc==0 and rows[1]['stdout'].get('dup_of')=='ver1'
    assert rows[0]['errors']['count']==rows[1]['errors']['count']==0
    assert Path(rows[1]['errors']['file']).read_bytes()==b''


def test_dedup_never_drops_success_uppercase_diagnostic(capsys, tmp_path, monkeypatch):
    import os
    executable = tmp_path / 'pytest'
    executable.write_text('#!/bin/sh\nprintf "ERROR: diagnostic\\n"\n')
    executable.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path) + os.pathsep + os.environ['PATH'])
    rc, rows = call(capsys, '--cmd', 'id=diag1 :: pytest --version',
                    '--cmd', 'id=diag2 :: pytest --version')
    assert rc == 0
    for row in rows:
        assert row['stdout'].get('dup_of') is None
        assert row['errors']['count'] == 1
        assert 'ERROR: diagnostic' in Path(row['errors']['file']).read_text()


def test_config_filter_bypasses_min_length_and_ratio_gate():
    from multi_cli.plugins import process
    for ident, cfg in [
        ('min-filter', {'min_input_length': 1000, 'filter': '|KEEP'}),
        ('ratio-filter', {'plugins': {'generic': {'filter': '|KEEP'}}}),
    ]:
        text = 'KEEP ' + 'x' * 400 + '\nsecret-unmatched\n'
        row = process({'id': ident, 'cmd': 'unmatched-command', 'status': 'ok', 'exit': 0,
                       'stdout': store.spill(ident, 'stdout', text),
                       'stderr': store.spill(ident, 'stderr', '')}, cfg)
        assert row['filter']['matched'] == 1
        view = Path(row['view']['path']).read_text()
        assert view == 'KEEP ' + 'x' * 400
        assert 'secret-unmatched' not in view


def test_failure_uppercase_and_rust_panic_are_preserved_in_sidecar():
    from multi_cli.plugins import process
    diagnostics = ['FAILED: case A', 'FATAL: case B', 'thread main panicked at src/main.rs:42: bad']
    text = '\n'.join(diagnostics) + '\n'
    row = process({'id':'critical-cases', 'cmd':'unknown failure', 'status':'error', 'exit':1,
                   'stdout':store.spill('critical-cases','stdout', text),
                   'stderr':store.spill('critical-cases','stderr', '')}, {})
    sidecar = Path(row['errors']['file']).read_text()
    assert row['errors']['count'] == 3
    assert all(line in sidecar for line in diagnostics)


def test_gain_and_processing_ratio_include_filtered_read(capsys, tmp_path):
    from multi_cli.plugins import _metrics
    source = tmp_path / 'lines.txt'
    source.write_text('KEEP important\n' + 'ordinary long line\n' * 50)
    rc, rows = call(capsys, '--filter', '|KEEP', '--gain', '--read', f'id=ratio-read :: {source}')
    assert rc == 0
    row = rows[0]
    raw, view = row['read']['bytes'], row['view']['bytes']
    assert row['processing']['ratio'] == round(view / raw, 3)
    raw_text = Path(row['read']['path']).read_text()
    view_text = Path(row['view']['path']).read_text()
    assert _metrics.gain(rows, {})['raw_tokens'] == _metrics.tokens_count(raw_text)
    assert _metrics.gain(rows, {})['view_tokens'] == _metrics.tokens_count(view_text)
    assert _metrics.aggregate(rows)['read']['tokens_est'] == raw // 4
    records = [json.loads(line) for line in (store.metrics_path()).read_text().splitlines()]
    engine = [r for r in records if 'tokens_saved' in r]
    assert engine[-1]['tokens_saved'] == raw // 4 - view // 4


def test_processing_ratio_uses_final_view_including_error_summary():
    from multi_cli.plugins import process
    text = 'ordinary line\n' * 20
    # Ошибка только в stderr: view обязан дописать summary (и ratio его учитывает).
    row = process({'id':'ratio-error','cmd':'pytest -q','status':'error','exit':1,
                   'stdout':store.spill('ratio-error','stdout',text),
                   'stderr':store.spill('ratio-error','stderr',
                                        'ERROR: serious failure\n')}, {})
    # Ответ плагина уже содержит critical-строку stderr (6.20/6.22):
    # отдельная errors-секция не нужна.
    assert ('errors_section' in row['processing']['applied']
            or 'ERROR: serious failure' in Path(row['view']['path']).read_text())
    assert row['processing']['ratio'] == round(row['view']['bytes'] / row['stdout']['bytes'], 3)


def test_lossless_read_window_does_not_lose_middle(capsys, tmp_path):
    source = tmp_path / 'long-file'
    source.write_text(''.join(f'line-{i:04}\n' for i in range(350)))
    rc, rows = call(capsys, '--lossless', '--read', f'id=lossless-read :: {source} +1 350')
    assert rc == 0
    row = rows[0]
    view = Path(row['view']['path']).read_text()
    assert 'line-0000' in view and 'line-0175' in view and 'line-0349' in view
    assert 'lines omitted' not in view and 'lossless' in row['processing']['applied']


@pytest.mark.parametrize('cmd', ['cargo build', 'cargo clippy'])
def test_rust_stderr_preserves_diagnostic_without_progress(cmd):
    from multi_cli.plugins import process
    progress = ''.join(f'   Compiling dependency_{i} v0.1.0\n' for i in range(50))
    diagnostic = ('error[E0308]: mismatched types\n --> src/main.rs:3:5\n'
                  '  |\n3 |     42\n  |     ^^ expected `()`, found integer\n'
                  'error: could not compile `example`\n')
    ident = 'rust-err-' + cmd.split()[1]
    stderr = store.spill(ident, 'stderr', progress + diagnostic)
    row = process({'id':ident,'cmd':cmd,'status':'error','exit':1,
                   'stdout':store.spill(ident,'stdout',''),'stderr':stderr},{})
    view = Path(row['view']['path']).read_text()
    assert 'Compiling dependency_0' not in view
    assert 'src/main.rs:3:5' in view and 'expected `()`' in view
    assert len(view.encode()) < len((progress + diagnostic).encode()) * .8
    assert Path(stderr['path']).read_text() == progress + diagnostic


@pytest.mark.parametrize('mode', ['cli', 'global', 'plugin'])
def test_duplicate_filtered_commands_keep_metadata_and_strict_preview(capsys, cfg_factory, mode):
    if mode == 'global': cfg_factory({'filter':'|KEEP'})
    if mode == 'plugin': cfg_factory({'plugins':{'generic':{'filter':'|KEEP'}}})
    cmd = "python3 -c 'print(\"\\n\".join(\"KEEP \"+str(i) for i in range(220)))'"
    args = ['--detail', 'preview', '--cmd', f'id=first-filter :: {cmd}',
            '--cmd', f'id=second-filter :: {cmd}']
    if mode == 'cli': args = ['--filter', '|KEEP'] + args
    rc, rows = call(capsys, *args)
    assert rc == 0 and len(rows) == 2
    for row in rows:
        assert not row['stdout'].get('dup_of')
        assert row['filter']['matched'] == 220
        assert all('KEEP' in line for line in row['preview']['stdout'].splitlines())
        assert 'omitted' not in row['preview']['stdout']


def test_duplicate_commands_with_attributes_keep_row_attributes(capsys):
    rc, rows = call(capsys, '--attr', 'custom=value', '--cmd', 'id=attr1 :: printf hello',
                    '--cmd', 'id=attr2 :: printf hello')
    assert rc == 0 and all(row['attrs'] == {'custom':'value'} for row in rows)
    assert all(not row['stdout'].get('dup_of') for row in rows)


@pytest.mark.parametrize('cfg', [ {'filter':'|KEEP'},
    {'plugins':{'generic':{'filter':'|KEEP'}}}, {'_filter':'|KEEP'} ])
def test_view_preview_respects_filter_from_config_without_row_metadata(tmp_path, cfg):
    view = tmp_path/'view'; view.write_text('KEEP a\nKEEP b\nKEEP c\n')
    row = {'view':{'path':str(view)}, 'processing':{'plugin':'generic->next'}}
    result = executor._inline_preview(row, {**cfg, 'preview_head':1, 'preview_tail':0})
    assert result['stdout'] == 'KEEP a' and 'omitted' not in result['stdout']


@pytest.mark.parametrize('bad,message', [
    ({'plugins':'broken'}, 'plugins must'),
    ({'plugins':{'read':'broken'}}, 'plugin settings'),
    ({'plugins':{'generic':{'filter':42}}}, 'plugin filter'),
    ({'filter':42}, 'filter must'),
])
def test_invalid_filter_configuration_rejected_before_command(bad, message, cfg_factory, tmp_path, capsys):
    cfg_factory(bad)
    marker = tmp_path/'executed'
    rc, rows = call(capsys, '--cmd', f'id=invalid-config :: touch {marker}')
    assert rc == 2 and message in rows[0]['error'] and not marker.exists()


def test_null_plugins_and_filters_remain_valid(cfg_factory, capsys):
    cfg_factory({'plugins':None, 'filter':None})
    rc, rows = call(capsys, '--cmd', 'id=valid-null :: printf hello')
    assert rc == 0 and rows[0]['status'] == 'ok'


def test_timeout_does_not_hang_when_detached_child_keeps_pipes(tmp_path):
    import os
    import shlex
    import signal
    import sys
    import time
    pidfile = tmp_path/'detached.pid'
    program = ("import subprocess,sys,time; "
               "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'],start_new_session=True); "
               f"open({str(pidfile)!r},'w').write(str(p.pid)); "
               "print('partial-out',flush=True); print('partial-err',file=sys.stderr,flush=True); time.sleep(30)")
    cmd = f'{shlex.quote(sys.executable)} -c {shlex.quote(program)}'
    try:
        t0 = time.monotonic()
        row = executor._run_cmd('escaped-pipe', cmd, {'timeout':1, 'dedup':{'enabled':False}})
        assert time.monotonic()-t0 < 4
        assert row['status']=='timeout' and row['output_incomplete'] is True
        assert Path(row['stdout']['path']).read_bytes() == b'partial-out\n'
        assert Path(row['stderr']['path']).read_bytes() == b'partial-err\n'
    finally:
        if pidfile.exists():
            try: os.kill(int(pidfile.read_text()), signal.SIGKILL)
            except ProcessLookupError: pass


def test_timeout_reports_incomplete_when_parent_not_reaped(monkeypatch):
    import io
    import subprocess
    class StuckProcess:
        pid=123
        stdout=io.BytesIO()
        stderr=io.BytesIO()
        def communicate(self, timeout=None):
            raise subprocess.TimeoutExpired('fake', timeout, output=b'part', stderr=None)
        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired('fake', timeout)
    monkeypatch.setattr(executor.subprocess, 'Popen', lambda *a,**k:StuckProcess())
    monkeypatch.setattr(executor.os, 'killpg', lambda *a:None)
    row=executor._run_cmd('stuck-pipe','echo x',{'timeout':1,'dedup':{'enabled':False}})
    assert row['status']=='timeout' and row['output_incomplete']
    assert Path(row['stdout']['path']).read_bytes()==b'part'
    assert Path(row['stderr']['path']).read_bytes()==b''


@pytest.mark.parametrize('cap', [0, -1])
def test_zero_or_negative_unfiltered_preview_never_exposes_all_lines(tmp_path, cap):
    from multi_cli.plugins import _generic
    assert _generic.preview_lines('', cap) == ''
    result = _generic.preview_lines('private one\nprivate two\n', cap)
    assert 'omitted' in result and 'private' not in result
    view=tmp_path/'view'; view.write_text('private one\nprivate two\n')
    result=executor._inline_preview({'view':{'path':str(view)}}, {'preview_head':cap,'preview_tail':0})
    assert 'private' not in result['stdout'] and 'omitted' in result['stdout']


def test_zero_stderr_floor_budget_no_raw_leak(tmp_path):
    raw=tmp_path/'out'; raw.write_text('out-private\n')
    err=tmp_path/'err'; err.write_text('err-private\n')
    result=executor._inline_preview({'stdout':{'path':str(raw)},'stderr':{'path':str(err)}},
                                    {'preview_head':0,'preview_tail':0})
    assert 'out-private' not in result['stdout'] and 'err-private' not in result['stderr']
    assert 'omitted' in result['stdout'] and 'omitted' in result['stderr']


def test_preview_with_view_includes_stderr_within_shared_budget(tmp_path):
    view=tmp_path/'view'; view.write_text(''.join(f'view-{i}\n' for i in range(20)))
    err=tmp_path/'err'; err.write_text('unique stderr diagnostic\n')
    row={'view':{'path':str(view)},'stderr':{'path':str(err)}}
    result=executor._inline_preview(row, {'preview_head':4,'preview_tail':1,'stderr_floor':0.2})
    assert 'unique stderr diagnostic' in result['stderr']
    assert 'view-0' in result['stdout'] and 'omitted' in result['stdout']
    assert 'stderr.path' in result['omitted_note']


def test_preview_with_view_does_not_ignore_unreadable_stderr(tmp_path):
    view=tmp_path/'view'; view.write_text('view')
    result=executor._inline_preview({'view':{'path':str(view)}, 'stderr':{'path':str(tmp_path/'missing')}}, {})
    assert result['stdout']=='view' and 'stderr unavailable' in result['omitted_note']


def test_strict_preview_with_view_does_not_add_stderr(tmp_path):
    view=tmp_path/'view'; view.write_text('KEEP stdout\n')
    err=tmp_path/'err'; err.write_text('DROP stderr\n')
    row={'view':{'path':str(view)},'stderr':{'path':str(err)},'filter':{'expr':'|KEEP'}}
    result=executor._inline_preview(row,{})
    assert result['stdout']=='KEEP stdout' and result['stderr']==''


def test_cli_preview_keeps_stderr_when_view_exists(capsys):
    cmd = r"printf 'hello\n\n\n\n\n\n\n\n\n\n'; printf 'unique context\n' >&2"
    rc,rows=call(capsys,'--detail','preview','--cmd',f'id=preview-stderr :: {cmd}')
    assert rc==0 and rows[0].get('view')
    assert 'unique context' in rows[0]['preview']['stderr']


def test_preview_line_budget_does_not_count_terminal_newline():
    from multi_cli.plugins import _generic
    assert _generic.preview_lines('only diagnostic\n', 1) == 'only diagnostic\n'
    assert _generic.preview_lines('only diagnostic', 1) == 'only diagnostic'
    assert 'second' in _generic.preview_lines('first\nsecond\n', 1)


@pytest.mark.parametrize('replacement', ['delete', 'change'])
def test_read_signatures_scans_the_same_opened_snapshot(tmp_path, monkeypatch, capsys, replacement):
    from multi_cli import symbols
    path=tmp_path/'snapshot.py'; path.write_bytes(b'def original():\r    pass\r\n')
    original=symbols.scan_text
    def race(name, text, **kwargs):
        if replacement == 'delete': path.unlink()
        else: path.write_text('def changed():\n    pass\n')
        return original(name, text, **kwargs)
    monkeypatch.setattr(symbols, 'scan_text', race)
    rc, rows=call(capsys,'--read',f'id=snapshot :: {path} signatures')
    assert rc==0 and rows[0]['symbols']['total']==1
    assert Path(rows[0]['read']['path']).read_text()=='1: def original\n'


def test_symbol_snapshot_scanner_uses_universal_newlines(tmp_path):
    from multi_cli import symbols
    path=tmp_path/'line-endings.py'; path.write_bytes(b'def a():\rdef b():\r\ndef c():\n')
    rows, meta=symbols.scan(str(path))
    snapshot_rows, snapshot_meta=symbols.scan_text(str(path),path.read_bytes().decode())
    assert rows == snapshot_rows and meta == snapshot_meta
    assert [(r['line'],r['name']) for r in rows]==[(1,'a'),(2,'b'),(3,'c')]


def test_read_window_preserves_unicode_separator_within_physical_line(tmp_path,capfdbinary):
    import hashlib
    source=tmp_path/'unicode-lines.txt'
    original='alpha\u2028beta\x85gamma\x0bdelta\r\nlast\r'.encode('utf-8')
    source.write_bytes(original)
    row=executor._run_read('unicode-window',f'{source} +1 1',{'dedup':{'enabled':False}})
    expected='alpha\u2028beta\x85gamma\x0bdelta\r\n'.encode('utf-8')
    assert row['status']=='ok' and row['total_lines']==2 and not row['eof']
    assert Path(row['read']['path']).read_bytes()==expected
    assert row['read']['sha256']==hashlib.sha256(expected).hexdigest()
    assert executor.main(['--expand','unicode-window','--bytes'])==0
    assert capfdbinary.readouterr().out==expected
    second=executor._run_read('unicode-second',f'{source} +2 1',{'dedup':{'enabled':False}})
    assert second['total_lines']==2 and second['eof']
    assert Path(second['read']['path']).read_bytes()==b'last\r'


@pytest.mark.parametrize('separator',['\u2028','\u2029','\x85','\x0b'])
def test_strict_preview_keeps_embedded_unicode_separator_on_matched_line(tmp_path, separator):
    view=tmp_path/'view'; view.write_text(f'KEEP first{separator}part\nKEEP second\n')
    row={'view':{'path':str(view)},'filter':{'expr':'|KEEP'}}
    result=executor._inline_preview(row,{'preview_head':1,'preview_tail':0})
    assert result['stdout']==f'KEEP first{separator}part'
    assert all('KEEP' in line for line in result['stdout'].split('\n'))


def test_strict_preview_empty_and_terminal_newline(tmp_path):
    view=tmp_path/'view'; row={'view':{'path':str(view)},'filter':{'expr':'|KEEP'}}
    view.write_text('')
    assert executor._inline_preview(row,{'preview_head':1,'preview_tail':0})['stdout']==''
    view.write_text('KEEP\n')
    assert executor._inline_preview(row,{'preview_head':1,'preview_tail':0})['stdout']=='KEEP'


def test_read_signatures_supports_recoverable_symbol_windows(tmp_path, capsys, monkeypatch):
    from multi_cli import symbols
    source=tmp_path/'source with spaces.py'
    source.write_text(''.join(f'def f{i}(): pass\n' for i in range(5)))
    monkeypatch.setattr(symbols, 'MAX_ROWS', 2)
    rc, a=call(capsys,'--read',f'id=sig-a :: {source} +1 3 signatures')
    assert rc==0 and a[0]['total_lines']==5 and a[0]['symbols']['total']==5
    assert a[0]['offset']==1 and a[0]['limit']==2 and not a[0]['eof']
    assert Path(a[0]['read']['path']).read_text() == '1: def f0\n2: def f1\n'
    assert f"'{source}' +3 2 signatures" in a[0]['hint']
    rc, b=call(capsys,'--read',f'id=sig-b :: {source} +3 2 signatures')
    assert rc==0 and b[0]['offset']==3 and not b[0]['eof']
    assert Path(b[0]['read']['path']).read_text() == '3: def f2\n4: def f3\n'
    rc, c=call(capsys,'--read',f'id=sig-c :: {source} +5 2 signatures')
    assert rc==0 and c[0]['eof'] and c[0]['symbols']['truncated']
    assert Path(c[0]['read']['path']).read_text() == '5: def f4\n'
    old=Path(c[0]['read']['path']).read_bytes()
    rc, bad=call(capsys,'--read',f'id=sig-c :: {source} +6 2 signatures')
    assert rc==1 and bad[0]['error']=='offset beyond EOF'
    assert Path(c[0]['read']['path']).read_bytes()==old


def test_read_window_hint_quotes_path_with_spaces(tmp_path, capsys):
    source=tmp_path/'a file'; source.write_text('a\nb\n')
    rc, rows=call(capsys,'--read',f'id=quoted-hint :: {source} +1 1')
    assert rc==0 and f"'{source}' +2 1" in rows[0]['hint']


def test_unquoted_spaced_path_with_signatures(tmp_path,capsys):
    path=tmp_path/'module with space.py'; path.write_text('def hello(): pass\n')
    rc, rows=call(capsys,'--read',f'id=signature-spaces :: {path} signatures')
    assert rc==0 and Path(rows[0]['read']['path']).read_text()=='1: def hello\n'
    assert rows[0]['symbols']['total']==1


@pytest.mark.parametrize('signatures', [False, True])
def test_next_window_hint_is_a_runnable_quoted_read(tmp_path, capsys, signatures):
    import shlex
    source=tmp_path/"a 'quote' and spaces.py"
    source.write_text('def one(): pass\ndef two(): pass\n')
    suffix=' signatures' if signatures else ''
    rc, rows=call(capsys,'--read',f'id=first :: {shlex.quote(str(source))} +1 1{suffix}')
    assert rc==0
    command=rows[0]['hint'].split('command example: ',1)[1].split(' (id=NEXT placeholder)',1)[0]
    argv=shlex.split(command)
    assert argv[:2]==['multi-exec','--read']
    rc, next_rows=call(capsys,*argv[1:])
    assert rc==0 and next_rows[0]['id']=='NEXT' and next_rows[0]['offset']==2
    expected='2: def two\n' if signatures else 'def two(): pass\n'
    assert Path(next_rows[0]['read']['path']).read_text()==expected


def test_empty_read_has_no_phantom_line_or_wrong_next_window(tmp_path,capsys):
    source=tmp_path/'empty'; source.write_bytes(b'')
    rc, rows=call(capsys,'--read',f'id=empty-read :: {source}')
    assert rc==0 and rows[0]['total_lines']==0 and rows[0]['eof']
    view=Path(rows[0]['view']['path']).read_text()
    assert 'lines none of 0' in view and 'next window' not in rows[0].get('hint','')
    rc, rows=call(capsys,'--filter','|KEEP','--read',f'id=empty-filter :: {source}')
    assert rc==0 and rows[0]['filter']=={'expr':'|KEEP','matched':0,'total':0}
    assert Path(rows[0]['view']['path']).read_bytes()==b''


def test_empty_stdout_filter_has_zero_total(capsys):
    rc, rows=call(capsys,'--filter','|KEEP','--cmd','id=empty-stdout :: true')
    assert rc==0 and rows[0]['filter']=={'expr':'|KEEP','matched':0,'total':0}


def test_batch_read_keeps_validated_path_after_earlier_command_deletes_file(tmp_path,capsys):
    import shlex
    prefix=tmp_path/'prefix'; prefix.write_text('WRONG FILE\n')
    target=tmp_path/'prefix spaced'; target.write_text('correct file\n')
    spec=f'{target} +1 1'
    rc, rows=call(capsys, '--cmd',f'id=remove :: rm -- {shlex.quote(str(target))}',
                  '--read',f'id=read-after :: {spec}')
    assert rc==1 and rows[0]['status']=='ok'
    assert rows[1]['status']=='error' and rows[1]['error']=='not found'
    assert rows[1]['file']==str(target) and rows[1]['cmd']==spec
    assert prefix.read_text()=='WRONG FILE\n'


def test_view_hash_covers_command_read_and_dedup_snapshots(capsys,tmp_path):
    import hashlib
    source=tmp_path/'many-lines'
    source.write_text(''.join(f'line {i}\n' for i in range(300)))
    rows=[]
    for ident in ('view-first','view-copy'):
        rc, result=call(capsys,'--cmd',f'id={ident} :: cat {source}')
        assert rc==0 and result[0].get('view')
        rows.append(result[0])
    assert rows[1]['stdout']['dup_of']=='view-first'
    rc, result=call(capsys,'--read',f'id=view-read :: {source} +1 20')
    assert rc==0 and result[0].get('view')
    rows.extend(result)
    for item in rows:
        view=item['view']
        assert view['sha256']==hashlib.sha256(Path(view['path']).read_bytes()).hexdigest()


@pytest.mark.parametrize('cfg', [{}, {'_filter':'|KEEP'}, {'_raw':True}])
def test_failed_command_hint_points_to_complete_stderr_even_when_view_omits_it(cfg):
    row=executor._run_cmd('stderr-hint',
        "printf 'KEEP yes\\n'; printf 'ordinary compiler context\\nunique detail\\n' >&2; exit 1", cfg)
    assert row['status']=='error'
    path=row['stderr']['path']
    assert path in row['hint'] and 'captured stderr:' in row['hint']
    assert Path(path).read_bytes()==b'ordinary compiler context\nunique detail\n'
    if cfg.get('_filter'):
        assert Path(row['view']['path']).read_text()=='KEEP yes'


def test_failed_whitespace_stderr_still_has_diagnostic_reference():
    row=executor._run_cmd('stderr-space', "printf '  \\n' >&2; exit 2", {})
    assert row['stderr']['path'] in row['hint']
    assert Path(row['stderr']['path']).read_bytes()==b'  \n'


def test_exec_error_diagnostic_reference_is_in_emitted_row(capsys):
    rc, rows=call(capsys, '--detail','preview','--filter','|KEEP', '--cmd',
                  "id=compiler-hint :: printf 'KEEP stdout\\n'; printf 'location: unique-detail\\n' >&2; exit 1")
    assert rc==1 and len(rows)==1
    row=rows[0]
    assert row['stderr']['path'] in row['hint']
    assert row['preview']['stderr']==''
    assert Path(row['stderr']['path']).read_text()=='location: unique-detail\n'


def test_ratio_gate_uses_final_candidate_after_error_summary():
    from multi_cli.plugins import process
    text='visible\n'
    # Итоговый кандидат = stdout + диагностика stderr: он больше исходника,
    # поэтому gate обязан смотреть на финальный текст, а не на промежуточный.
    row=process({'id':'ratio-final-gate','cmd':'other', 'status':'error','exit':1,
                 'stdout':store.spill('ratio-final-gate','stdout',text),
                 'stderr':store.spill('ratio-final-gate','stderr',
                                      'ERROR: first\n')}, {})
    assert not row.get('view') and row['processing']['state']=='skipped_not_smaller'
    assert row['processing']['ratio']==1.0 and 'ratio_gate' in row['processing']['applied']
    assert 'ERROR: first' in Path(row['errors']['file']).read_text()
    assert Path(row['stdout']['path']).read_text()==text


def test_ratio_gate_accounts_for_safe_list_reduction():
    from multi_cli.plugins import process
    text='visible\n<tool_use '+('x'*500)+'\n'
    row=process({'id':'ratio-safe-gate','cmd':'other','status':'ok','exit':0,
                 'stdout':store.spill('ratio-safe-gate','stdout',text),
                 'stderr':store.spill('ratio-safe-gate','stderr','')}, {})
    assert row['processing']['state']=='applied'
    assert Path(row['view']['path']).read_text()=='visible\n'
    assert row['processing']['ratio']==round(row['view']['bytes']/row['stdout']['bytes'],3)


def test_error_inline_cap_does_not_fallback_to_uncapped_raw():
    from multi_cli.plugins import process
    text=''.join(f'ERROR: short {i}\n' for i in range(11))
    row=process({'id':'ratio-error-cap','cmd':'other','status':'error','exit':1,
                 'stdout':store.spill('ratio-error-cap','stdout',text),
                 'stderr':store.spill('ratio-error-cap','stderr','')}, {})
    view=Path(row['view']['path']).read_text()
    assert 'errors_inline_cap' in row['processing']['applied']
    assert 'ratio_gate' not in row['processing']['applied']
    assert sum('ERROR: short' in line for line in view.splitlines())==10
    assert row['errors']['count']==11
    assert row['processing']['ratio'] > 0.9


def test_safe_markers_not_reintroduced_by_critical_recovery_or_error_summary():
    from multi_cli.plugins import process
    text='visible\nERROR: <tool_use payload\n' + 'normal line\n'*80
    err='ERROR: <system-reminder> unsafe stderr\n'
    row=process({'id':'safe-recovery','cmd':'unknown','status':'error','exit':1,
                 'stdout':store.spill('safe-recovery','stdout',text),
                 'stderr':store.spill('safe-recovery','stderr',err)}, {})
    view=Path(row['view']['path']).read_text()
    assert '<tool_use' not in view and '<system-reminder>' not in view
    assert 'visible' in view and 'safe_list' in row['processing']['applied']
    assert '<tool_use' in Path(row['errors']['file']).read_text()
    assert Path(row['stdout']['path']).read_text()==text


def test_safe_list_empty_view_does_not_fall_back_to_unfiltered_preview():
    from multi_cli.plugins import process
    text='ERROR: <tool_use payload\n'
    row=process({'id':'safe-empty','cmd':'unknown','status':'ok','exit':0,
                 'stdout':store.spill('safe-empty','stdout',text),
                 'stderr':store.spill('safe-empty','stderr','')}, {})
    view=Path(row['view']['path']).read_text()
    assert '<tool_use' not in view
    assert '<tool_use' not in executor._inline_preview(row, {})['stdout']
    assert Path(row['stdout']['path']).read_text()==text


def test_safe_list_removes_markers_introduced_only_by_error_summary():
    from multi_cli.plugins import process
    text='visible\n'+'normal line\n'*80
    row=process({'id':'safe-summary-only','cmd':'unknown','status':'error','exit':1,
                 'stdout':store.spill('safe-summary-only','stdout',text),
                 'stderr':store.spill('safe-summary-only','stderr','ERROR: <tool_use risky\n')}, {})
    view=Path(row['view']['path']).read_text()
    assert '<tool_use' not in view and 'safe_list' in row['processing']['applied']
    assert '<tool_use' in Path(row['errors']['file']).read_text()


def test_marker_discarded_by_noise_cannot_return_via_min_length_or_ratio_fallback():
    from multi_cli.plugins import process
    text='visible\nnpm WARN <tool_use hidden\n'
    row=process({'id':'safe-noise','cmd':'unknown','status':'ok','exit':0,
                 'stdout':store.spill('safe-noise','stdout',text),
                 'stderr':store.spill('safe-noise','stderr','')},
                {'min_input_length':1000})
    assert 'min_input_length' not in row['processing']['applied']
    assert 'ratio_gate' not in row['processing']['applied']
    assert '<tool_use' not in Path(row['view']['path']).read_text()
    assert '<tool_use' not in executor._inline_preview(row,{})['stdout']


def test_ratio_gate_uses_raw_spill_bytes_for_invalid_utf8():
    from multi_cli.plugins import process
    raw=b'\xff'*100+b'\n'*100
    row=process({'id':'ratio-invalid-utf8','cmd':'unknown','status':'ok','exit':0,
                 'stdout':store.spill('ratio-invalid-utf8','stdout',raw),
                 'stderr':store.spill('ratio-invalid-utf8','stderr',b'')}, {})
    assert row['stdout']['bytes']==len(raw)
    assert not row.get('view') and 'ratio_gate' in row['processing']['applied']
    assert row['processing']['ratio']==1.0
    assert Path(row['stdout']['path']).read_bytes()==raw


def test_json_compaction_preserves_duplicate_keys_exact_numbers_and_escapes():
    from multi_cli.plugins import _generic, process
    original='  { "x": 1e1000, "x": 0.123456789012345678901, "str": "a \\u0062 \\\" c", "arr": [ 1, 2 ] }\n'
    expected='{"x":1e1000,"x":0.123456789012345678901,"str":"a \\u0062 \\\" c","arr":[1,2]}'
    assert _generic.json_compact(original)==expected
    assert _generic.is_json(expected)
    row=process({'id':'json-exact-lexemes','cmd':'unknown','status':'ok','exit':0,
                 'stdout':store.spill('json-exact-lexemes','stdout',original),
                 'stderr':store.spill('json-exact-lexemes','stderr','')}, {'ratio_gate':2})
    assert Path(row['view']['path']).read_text()==expected
    assert Path(row['stdout']['path']).read_text()==original


def test_json_compaction_does_not_serialize_nonstandard_nan():
    from multi_cli.plugins import _generic
    text=' { "x": NaN } '
    assert _generic.json_compact(text)==text


@pytest.mark.parametrize('dates', [['--since','2020-01-01'], ['--until','2020-01-01'],
                                    ['--attr','since=2020-01-01'], ['--attr','until=2020-01-01']])
def test_unsupported_date_filter_rejected_before_any_batch_execution(dates, tmp_path, capsys):
    marker=tmp_path/'do-not-create'
    source=tmp_path/'source'; source.write_text('text')
    rc, rows=call(capsys,*dates, '--read',f'id=read-first :: {source}',
                  '--cmd',f'id=unsafe-date :: touch {marker}')
    assert rc==2 and 'unsupported for command unsafe-date' in rows[0]['error']
    assert not marker.exists() and not (store.day_dir()/'read-first.read').exists()


@pytest.mark.parametrize('option', ['--since-as-filter', '--max-age', '--min-age'])
@pytest.mark.parametrize('joined', [False, True])
def test_git_date_internal_flag_conflicts_reject_batch(option, joined, tmp_path, capsys):
    # These git revision options can replace an injected --since/--until.
    flag = option + ('=0' if joined else ' 0')
    source = tmp_path/'input'; source.write_text('must not be read')
    rc, rows = call(capsys, '--since', '2100-01-01',
                    '--read', f'id=date-first :: {source}',
                    '--cmd', f'id=git-conflict :: git log {flag}')
    assert rc == 2 and 'cannot be safely applied' in rows[0]['error']
    assert not (store.day_dir()/'date-first.read').exists()


def test_expand_rejects_busy_id_and_legacy_source(capsys):
    body=store.spill('source-lock','stdout','content')
    store.spill('legacy-lock','ref',json.dumps({'id':'source-lock','channel':'stdout',
                                               'sha256':body['sha256']}))
    fd=store.acquire_id_lock('source-lock')
    try:
        assert executor.main(['--expand','source-lock']) == 2
        assert 'id is already in use' in capsys.readouterr().out
        assert executor.main(['--expand','legacy-lock']) == 2
        assert 'no spill' in capsys.readouterr().out
    finally:
        store.release_id_lock(fd)
    assert executor.main(['--expand','legacy-lock']) == 0
    assert capsys.readouterr().out == 'content'


def test_expand_lock_error_is_structured(monkeypatch,capsys):
    def broken(_id):
        raise OSError('lock failure')
    monkeypatch.setattr(store,'acquire_id_lock',broken)
    assert executor.main(['--expand','locked']) == 2
    assert 'cannot lock id=locked' in capsys.readouterr().out


def test_expand_lock_works_across_processes(tmp_path):
    import subprocess
    import sys
    store.spill('concurrent-expand','stdout','old-result')
    fd=store.acquire_id_lock('concurrent-expand')
    try:
        result=subprocess.run([sys.executable,'-m','multi_cli.exec','--expand','concurrent-expand'],
                              capture_output=True,text=True,timeout=5)
        assert result.returncode == 2
        assert 'already in use' in json.loads(result.stdout)['error']
        assert 'old-result' not in result.stdout
    finally:
        store.release_id_lock(fd)
    result=subprocess.run([sys.executable,'-m','multi_cli.exec','--expand','concurrent-expand'],
                          capture_output=True,text=True,timeout=5)
    assert result.returncode == 0 and result.stdout == 'old-result'


def test_error_cap_handles_truncated_transformed_lines():
    from multi_cli.plugins import process
    text=''.join(f'ERROR: issue-{i:02} ' + 'x'*400 + '\n' for i in range(20))
    row=process({'id':'cap-transformed','cmd':'pytest -q','status':'error','exit':1,
                 'stdout':store.spill('cap-transformed','stdout',text),
                 'stderr':store.spill('cap-transformed','stderr','')}, {})
    view=Path(row['view']['path']).read_text()
    assert sum('ERROR: issue-' in line for line in view.splitlines()) == 10
    assert 'errors_inline_cap' in row['processing']['applied']
    assert all(f'ERROR: issue-{i:02}' in Path(row['errors']['file']).read_text() for i in range(20))
    assert Path(row['stdout']['path']).read_text() == text


def test_error_cap_applies_to_repetitions_and_min_length():
    from multi_cli.plugins import process
    text='ERROR: repeated\n'*20
    row=process({'id':'cap-repeated','cmd':'unknown','status':'error','exit':1,
                 'stdout':store.spill('cap-repeated','stdout',text),
                 'stderr':store.spill('cap-repeated','stderr','')},
                {'min_input_length':10000})
    view=Path(row['view']['path']).read_text()
    assert view.count('ERROR: repeated') == 1
    assert 'errors_inline_cap' in row['processing']['applied']
    assert 'min_input_length' not in row['processing']['applied']
    assert Path(row['errors']['file']).read_text() == 'ERROR: repeated ×20\n'


def test_git_since_keeps_newer_ancestors_behind_older_commit(tmp_path,monkeypatch,capsys):
    import os
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    for year in (2023, 2020, 2024):
        env={**os.environ, 'GIT_AUTHOR_DATE':f'{year}-01-01T12:00:00+0000',
             'GIT_COMMITTER_DATE':f'{year}-01-01T12:00:00+0000'}
        subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                        'commit','--allow-empty','-qm',str(year)],cwd=tmp_path,env=env,check=True)
    monkeypatch.chdir(tmp_path)
    rc,rows=call(capsys,'--since','2022-01-01','--cmd','id=nonmonotonic :: git log --format=%s')
    assert rc==0
    assert Path(rows[0]['stdout']['path']).read_text().splitlines()==['2024','2023']
    assert '--since-as-filter=@' in rows[0]['cmd_executed']


def test_git_status_nul_output_is_not_rewritten_or_truncated(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    for i in range(40):
        (tmp_path/f'file_{i:02}_name.txt').write_text('data')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    expected=subprocess.run(['git','status','-z'],capture_output=True,check=True).stdout
    assert len(expected)>300 and b'\0' in expected
    rc,rows=call(capsys,'--cmd','id=status-nul :: git status -z')
    row=rows[0]
    assert rc==0 and row['cmd_executed']=='git status -z'
    assert Path(row['stdout']['path']).read_bytes()==expected
    assert 'view' not in row and row['processing']['state']=='skipped_nul_stdout'
    assert 'expand --bytes' in row['hint']


def test_nul_output_preserves_stderr_sidecar_without_unfiltered_summary():
    from multi_cli.plugins import process
    row=process({'id':'nul-errors','cmd':'pytest','status':'error','exit':1,
                 'stdout':store.spill('nul-errors','stdout',b'file\0data'),
                 'stderr':store.spill('nul-errors','stderr','ERROR: failed\n')}, {})
    assert not row.get('view') and 'ERROR: failed' in Path(row['errors']['file']).read_text()
    assert 'nul_stdout_passthrough' in row['processing']['applied']


def test_nul_output_with_explicit_filter_keeps_strict_view(capsys):
    rc,rows=call(capsys,'--filter','|KEEP','--cmd',r"id=nul-filter :: printf 'KEEP\000ok\nDROP\000bad\n'")
    row=rows[0]; assert rc==0
    assert 'KEEP' in Path(row['view']['path']).read_text()
    assert 'DROP' not in Path(row['view']['path']).read_text()


@pytest.mark.parametrize('cmd',['git status -z','git status -sz','git status -bz'])
def test_git_status_nul_flags_skip_defaults(cmd):
    from multi_cli.plugins import pre_rewrite
    pre=pre_rewrite(cmd,{})
    assert pre['exec']==cmd and not pre['defaults_used']


def test_git_status_pathspec_separator_skips_defaults(tmp_path,monkeypatch,capsys):
    import subprocess
    from multi_cli.plugins import pre_rewrite
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'-z').write_text('untracked')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    command='git status -- -z'
    assert pre_rewrite(command,{})['exec']==command
    expected=subprocess.run(['git','status','--','-z'],capture_output=True,check=True).stdout
    rc,rows=call(capsys,'--cmd',f'id=status-pathspec :: {command}')
    assert rc==0 and Path(rows[0]['stdout']['path']).read_bytes()==expected


def test_git_status_preserves_very_long_paths_in_view(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    parts=['d'*110,'e'*110,'f'*110,'important_file.txt']
    path=tmp_path.joinpath(*parts); path.parent.mkdir(parents=True); path.write_text('new')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--cmd','id=status-long :: git status --untracked-files=all')
    row=rows[0]; assert rc==0
    expected='/'.join(parts)
    assert len(expected)>300 and expected in Path(row['stdout']['path']).read_text()
    assert expected in Path(row['view']['path']).read_text()


@pytest.mark.parametrize('suffix',[''," '--format=%(refname:short)'"])
def test_git_branch_keeps_long_branch_names_in_view(tmp_path,monkeypatch,capsys,suffix):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                    'commit','--allow-empty','-qm','initial'],cwd=tmp_path,check=True)
    branch='feature/' + '/'.join(ch*110 for ch in 'xyz')
    subprocess.run(['git','branch',branch],cwd=tmp_path,check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--cmd',f'id=branch-long :: git branch{suffix}')
    row=rows[0]; assert rc==0
    assert branch in Path(row['stdout']['path']).read_text()
    effective=row.get('view') or row['stdout']
    assert branch in Path(effective['path']).read_text()


@pytest.mark.parametrize('flag',['-b','--branch','--long','-bs','-sb'])
def test_git_status_explicit_format_and_branch_flags_keep_native_output(flag,tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'untracked.txt').write_text('work')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    expected=subprocess.run(['git','status',flag],capture_output=True,check=True).stdout
    rc,rows=call(capsys,'--cmd',f'id=status-format :: git status {flag}')
    row=rows[0]
    assert rc==0 and row['cmd_executed']==f'git status {flag}'
    assert not row['processing']['defaults_used']
    assert Path(row['stdout']['path']).read_bytes()==expected


def test_duplicate_command_view_metadata_ratio_and_lines(capsys,tmp_path,monkeypatch):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'name.txt').write_text('work')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,first=call(capsys,'--cmd','id=ratio-original :: git status')
    rc,second=call(capsys,'--cmd','id=ratio-duplicate :: git status')
    a,b=first[0],second[0]
    assert rc==0 and b['stdout']['dup_of']=='ratio-original' and a.get('view')
    data=Path(b['view']['path']).read_bytes()
    assert data and not data.endswith(b'\n')
    assert b['view']['lines']==a['view']['lines']==data.count(b'\n')+1
    assert b['processing']['ratio']==a['processing']['ratio']==round(len(data)/b['stdout']['bytes'],3)


def test_duplicate_read_view_ratio_matches_published_bytes(capsys,tmp_path):
    source=tmp_path/'source'; source.write_text(''.join(f'line {i}\n' for i in range(30)))
    rc,first=call(capsys,'--read',f'id=ratio-read-original :: {source} +1 5')
    rc,second=call(capsys,'--read',f'id=ratio-read-duplicate :: {source} +1 5')
    a,b=first[0],second[0]
    assert rc==0 and b['read']['dup_of']=='ratio-read-original' and b.get('view')
    assert b['processing']['ratio']==a['processing']['ratio']==round(b['view']['bytes']/b['read']['bytes'],3)


def test_git_remote_keeps_long_urls_in_view(tmp_path,monkeypatch,capsys,cfg_factory):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    url='https://example.invalid/' + 'x'*310 + '/repo.git'
    subprocess.run(['git','remote','add','origin',url],cwd=tmp_path,check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    cfg_factory({'plugins':{'git/remote':{'ratio_gate':2.0}}})
    rc,rows=call(capsys,'--cmd','id=remote-long :: git remote -v')
    row=rows[0]
    assert rc==0 and url in Path(row['stdout']['path']).read_text()
    assert url in Path(row['view']['path']).read_text()


@pytest.mark.parametrize('patharg',["file.txt", "'file with spaces.txt'"])
@pytest.mark.parametrize('dates',[[],['--since','2000-01-01']])
def test_git_log_default_limit_precedes_implicit_pathspec(tmp_path,monkeypatch,capsys,patharg,dates):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    for name in ['file.txt','file with spaces.txt']:
        (tmp_path/name).write_text('data\n')
    subprocess.run(['git','add','.'],cwd=tmp_path,check=True)
    subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                    'commit','-qm','path fact'],cwd=tmp_path,check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    command=f'git log --format=%s {patharg}'
    rc,rows=call(capsys,*dates,'--cmd',f'id=log-path :: {command}')
    assert rc==0
    assert Path(rows[0]['stdout']['path']).read_text()=='path fact\n'
    assert rows[0]['processing']['defaults_used']
    assert rows[0]['cmd_executed'].index('-n 10') < rows[0]['cmd_executed'].index(patharg)


def test_git_log_quoted_executable_skips_unsafe_default_insertion():
    from multi_cli.plugins import pre_rewrite
    pre=pre_rewrite("'git' log --format=%s file.txt",{})
    assert not pre['defaults_used']
    assert "'git' log --format=%s file.txt" in pre['exec']


def test_git_add_failure_has_no_false_staged_confirmation(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--cmd','id=add-failure :: git add -- nonexistent.txt')
    row=rows[0]
    assert rc==1 and row['status']=='error' and row['exit']!=0
    assert Path(row['stderr']['path']).read_bytes()
    view=Path(row['view']['path']).read_text() if row.get('view') else ''
    assert 'staged' not in view and 'git add completed' not in view
    assert 'on_empty' not in row['processing']['applied']


def test_git_add_successful_noop_does_not_claim_changes_staged(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'tracked.txt').write_text('already committed\n')
    subprocess.run(['git','add','tracked.txt'],cwd=tmp_path,check=True)
    subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                    'commit','-qm','initial'],cwd=tmp_path,check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--cmd','id=add-noop :: git add tracked.txt')
    row=rows[0]
    assert rc==0 and not Path(row['stdout']['path']).read_bytes()
    assert not subprocess.run(['git','diff','--cached','--name-only'],cwd=tmp_path,capture_output=True,check=True).stdout
    view=Path(row['view']['path']).read_text()
    assert 'git add completed (no stdout)' in view and 'staged' not in view


@pytest.mark.parametrize('status,exit_,timeout,incomplete',[
    ('error',1,False,False), ('timeout',124,True,False),
    ('ok',0,False,True), ('ok',0,True,False), ('ok',1,False,False)])
def test_on_empty_requires_complete_success(status,exit_,timeout,incomplete):
    from multi_cli.plugins import process
    row=process({'id':'add-uncertain','cmd':'git add file', 'status':status,'exit':exit_,
                 'timeout':timeout,'output_incomplete':incomplete,
                 'stdout':store.spill('add-uncertain','stdout',''),
                 'stderr':store.spill('add-uncertain','stderr','')}, {})
    assert 'on_empty' not in row['processing']['applied']
    assert not row.get('view')


@pytest.mark.parametrize('args',[
    ['--long'], ['--branch'], ['-b'], ['-bs'], ['--short'],
    ['--porcelain=v1'], ['--porcelain=v2','--branch'], ['--','tracked.txt'],
])
def test_git_status_explicit_format_view_keeps_order_and_sections(tmp_path,monkeypatch,capsys,args):
    import shlex
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'tracked.txt').write_text('old\n')
    subprocess.run(['git','add','tracked.txt'],cwd=tmp_path,check=True)
    subprocess.run(['git','-c','user.name=A','-c','user.email=a@example.test',
                    'commit','-qm','initial'],cwd=tmp_path,check=True)
    (tmp_path/'tracked.txt').write_text('changed\n')
    (tmp_path/'untracked.txt').write_text('new\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    expected=subprocess.run(['git','status',*args],capture_output=True,check=True).stdout
    cmd='git status '+shlex.join(args)
    rc,rows=call(capsys,'--cmd',f'id=status-explicit-view :: {cmd}')
    row=rows[0]; assert rc==0 and row['cmd_executed']==cmd
    actual=Path((row.get('view') or row['stdout'])['path']).read_bytes()
    assert actual==expected


def test_git_status_explicit_short_neutralizes_unsafe_markers(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    (tmp_path/'<system-reminder>.txt').write_text('new')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--cmd','id=status-unsafe :: git status --short')
    row=rows[0]; assert rc==0
    assert '<system-reminder>' in Path(row['stdout']['path']).read_text()
    view=Path(row['view']['path']).read_text()
    assert '[unsafe marker removed].txt' in view and '<system-reminder>' not in view


def test_git_status_explicit_short_does_not_preview_many_paths(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    for i in range(240):
        (tmp_path/f'file_{i:03}.txt').write_text('new')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    expected=subprocess.run(['git','status','--short'],capture_output=True,check=True).stdout
    rc,rows=call(capsys,'--cmd','id=status-many :: git status --short')
    row=rows[0]; assert rc==0 and Path(row['view']['path']).read_bytes()==expected
    assert b'file_120.txt' in expected and 'preview' not in row['processing']['applied']


def test_git_status_explicit_format_still_respects_filter(tmp_path,monkeypatch,capsys):
    import subprocess
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    for name in ['KEEP.txt','DROP.txt']:
        (tmp_path/name).write_text('new')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('MULTI_CLI_RESULTS',str(tmp_path.parent/(tmp_path.name+'-spill')))
    rc,rows=call(capsys,'--filter','|KEEP','--cmd','id=status-filter :: git status --short')
    row=rows[0]; assert rc==0
    view=Path(row['view']['path']).read_text()
    assert 'KEEP.txt' in view and 'DROP.txt' not in view
    assert 'filter' in row['processing']['applied']


@pytest.mark.parametrize('args', [[], ['--lossless'], ['--filter', '|KEEP']])
def test_read_view_neutralizes_agent_markers_and_keeps_raw(capsys, tmp_path, args):
    source = tmp_path / 'unsafe-read.txt'
    raw = b'KEEP before\r\nKEEP <system-reminder> note\rKEEP <tool_use x\nKEEP <antml: y\nDROP ordinary\n'
    source.write_bytes(raw)
    rc, rows = call(capsys, *args, '--read', f'id=unsafe-read :: {source} +1 5')
    assert rc == 0
    row = rows[0]
    assert Path(row['read']['path']).read_bytes() == raw
    view = Path(row['view']['path']).read_text()
    assert not any(marker in view for marker in ('<system-reminder>', '<tool_use', '<antml:'))
    assert view.count('[unsafe marker removed]') == 3
    assert 'KEEP before' in view and 'note' in view
    assert 'safe_list' in row['processing']['applied']
    if '--filter' in args:
        assert 'DROP ordinary' not in view
        assert row['filter']['matched'] == 4
        assert row['filter']['total'] == 5
    else:
        assert 'DROP ordinary' in view


def test_read_filter_is_reapplied_after_marker_neutralization(capsys, tmp_path):
    source = tmp_path / 'unsafe-filter.txt'
    source.write_text('<system-reminder> only\n<system-reminder> KEEP\nKEEP regular\n')
    rc, rows = call(capsys, '--filter', '|<system-reminder>', '--read', f'id=unsafe-filter :: {source}')
    assert rc == 0
    row = rows[0]
    assert Path(row['view']['path']).read_text() == ''
    assert row['filter'] == {'expr': '|<system-reminder>', 'matched': 0, 'total': 3}
    assert Path(row['read']['path']).read_text() == source.read_text()


def test_read_safe_list_survives_preview_and_range_ref(capsys, tmp_path):
    source = tmp_path / 'unsafe-long.txt'
    source.write_text('KEEP <system-reminder> first\n' + ''.join(f'line-{i:03}\n' for i in range(220)))
    rows = []
    for ident in ('unsafe-first', 'unsafe-second'):
        rc, result = call(capsys, '--read', f'id={ident} :: {source} +1 221')
        assert rc == 0
        rows.append(result[0])
    assert rows[1]['read'].get('dup_of') == 'unsafe-first'
    for row in rows:
        view = Path(row['view']['path']).read_text()
        assert '<system-reminder>' not in view
        assert 'KEEP [unsafe marker removed] first' in view
        assert 'lines omitted' in view
    assert b'<system-reminder>' in Path(rows[0]['read']['path']).read_bytes()


def test_read_range_ref_does_not_reuse_old_unsafe_view(capsys, tmp_path):
    import hashlib
    source = tmp_path / 'legacy.txt'
    source.write_text('KEEP <system-reminder> old\n')
    rc, result = call(capsys, '--read', f'id=old-read :: {source}')
    assert rc == 0
    old_view = Path(result[0]['view']['path'])
    legacy = b'[view by read]\nKEEP <system-reminder> old\n'
    old_view.write_bytes(legacy)
    index = store.day_dir() / '_dedup.jsonl'
    entries = [json.loads(line) for line in index.read_text().splitlines()]
    entries[-1]['view_sha256'] = hashlib.sha256(legacy).hexdigest()
    index.write_text(''.join(json.dumps(entry) + '\n' for entry in entries))
    rc, result = call(capsys, '--read', f'id=new-read :: {source}')
    assert rc == 0
    row = result[0]
    assert not row['read'].get('dup_of')
    assert '<system-reminder>' not in Path(row['view']['path']).read_text()
    assert '[unsafe marker removed]' in Path(row['view']['path']).read_text()


def test_read_range_ref_does_not_reuse_missing_view(capsys, tmp_path):
    source = tmp_path / 'no-view.txt'
    source.write_text('KEEP <tool_use old\n')
    rc, result = call(capsys, '--read', f'id=old-missing-view :: {source}')
    assert rc == 0
    Path(result[0]['view']['path']).unlink()
    index = store.day_dir() / '_dedup.jsonl'
    entries = [json.loads(line) for line in index.read_text().splitlines()]
    entries[-1]['view_sha256'] = None
    index.write_text(''.join(json.dumps(entry) + '\n' for entry in entries))
    rc, result = call(capsys, '--read', f'id=new-missing-view :: {source}')
    assert rc == 0
    row = result[0]
    assert not row['read'].get('dup_of')
    assert '<tool_use' not in Path(row['view']['path']).read_text()
    assert '[unsafe marker removed]' in Path(row['view']['path']).read_text()



def _line_ops(text, ops):
    """C3: эмуляция прежнего dict-API line_ops поверх OutputDoc."""
    from multi_cli.plugins._doc import OutputDoc
    doc = OutputDoc(text=text)
    if ops.get('keep_lines'):
        doc = doc.keep_lines(*ops['keep_lines'])
    if ops.get('remove_lines'):
        doc = doc.remove_lines(*ops['remove_lines'])
    if ops.get('dedup'):
        doc = doc.dedup_lines()
    if ops.get('group_by'):
        doc = doc.group_by_lines(ops['group_by'])
    if ops.get('regex_extract'):
        doc = doc.extract_lines(ops['regex_extract'])
    if ops.get('aggregate'):
        doc = doc.aggregate_lines(**ops['aggregate'])
    if ops.get('truncate_bytes'):
        doc = doc.truncate_bytes(ops['truncate_bytes'])
    if 'head' in ops or 'tail' in ops:
        doc = doc.head_tail(ops.get('head', 0), ops.get('tail', 0))
    return doc.text

@pytest.mark.parametrize('text,expected', [
    ('a.py:1:needle\n', 'a.py (1)\na.py:1:needle'),
    ('a.py:1:needle', 'a.py (1)\na.py:1:needle'),
    ('a.py:1:needle\n\n', 'a.py (1)\na.py:1:needle\nother (1 unmatched)\n'),
    ('', ''),
    ('\n', 'other (1 unmatched)\n'),
])
def test_group_by_counts_lines_not_terminal_newline(text, expected):
    assert _line_ops(text, {'group_by': r'^([^:]+):'}) == expected


@pytest.mark.parametrize('tool', ['grep', 'rg'])
def test_search_group_view_has_no_phantom_other(capsys, tmp_path, tool):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'input.txt'
    source.write_text('needle\n')
    rc, rows = call(capsys, '--cmd', f'id=group-search :: {tool} -n needle {source}')
    assert rc == 0
    row = rows[0]
    view = Path(row['view']['path']).read_text()
    assert 'other (1 unmatched)' not in view
    assert row['stdout']['bytes'] > 0


@pytest.mark.parametrize('tool,options,content', [
    ('grep', '-n', 'needle\n'),
    ('rg', '-n', 'needle\n'),
    ('grep', '-h', 'title: needle\n'),
    ('grep', '-nh', 'title: needle\n'),
    ('rg', '--no-filename', 'title: needle\n'),
])
def test_search_does_not_label_line_numbers_or_no_filename_text_as_files(capsys, tmp_path, tool, options, content):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'one.txt'
    source.write_text(content)
    rc, rows = call(capsys, '--cmd', f'id=ambiguous-group :: {tool} {options} needle {source}')
    assert rc == 0
    row = rows[0]
    view = Path(row['view']['path']).read_text()
    assert view.rstrip('\n') == Path(row['stdout']['path']).read_text().rstrip('\n')
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('tool', ['grep', 'rg'])
def test_search_explicit_filenames_still_group(capsys, tmp_path, tool):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'one.txt'
    source.write_text('needle\n')
    rc, rows = call(capsys, '--cmd', f'id=filename-group :: {tool} -nH needle {source}')
    assert rc == 0
    row = rows[0]
    assert f'{source} (1)' in Path(row['view']['path']).read_text()
    assert 'search_group_ambiguous' not in row['processing']['applied']


def test_search_group_options_stop_at_double_dash(capsys, tmp_path):
    source = tmp_path / 'one.txt'
    source.write_text('-h\n')
    rc, rows = call(capsys, '--cmd', f'id=group-separator :: grep -nH -- -h {source}')
    assert rc == 0
    row = rows[0]
    assert f'{source} (1)' in Path(row['view']['path']).read_text()
    assert 'search_group_ambiguous' not in row['processing']['applied']


@pytest.mark.parametrize('tool,options', [
    ('grep', ''), ('rg', ''),
    ('grep', '-Hc'), ('rg', '-Hc'),
    ('grep', '-Hl'), ('rg', '-Hl'),
    ('grep', '-H -C 1'), ('rg', '-H -C 1'),
    ('grep', '-H --context=1'), ('rg', '-H --context=1'),
    ('rg', '-H --heading'),
])
def test_search_ambiguous_modes_do_not_create_file_groups(capsys, tmp_path, tool, options):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'one.txt'
    source.write_text('before: context\ntitle: needle\nother: needle\nafter: context\n')
    rc, rows = call(capsys, '--cmd', f'id=ambiguous-mode :: {tool} {options} needle {source}')
    assert rc == 0
    row = rows[0]
    view = Path(row['view']['path']).read_text()
    raw = Path(row['stdout']['path']).read_text()
    assert view.rstrip('\n') == raw.rstrip('\n')
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('tool,options', [
    ('grep', '-i'), ('rg', '-i'),
    ('grep', '--'), ('rg', '--'),
    ('grep', '-i --'), ('rg', '-i --'),
])
def test_search_single_input_options_do_not_create_file_groups(capsys, tmp_path, tool, options):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'one.txt'
    source.write_text('title: needle\n')
    rc, rows = call(capsys, '--cmd', f'id=single-search :: {tool} {options} needle {source}')
    assert rc == 0
    row = rows[0]
    assert Path(row['view']['path']).read_text().rstrip('\n') == 'title: needle'
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('tool', ['grep', 'rg'])
def test_search_shell_redirection_does_not_create_file_groups(capsys, tmp_path, tool):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'input.txt'
    source.write_text('title: needle\n')
    rc, rows = call(capsys, '--cmd', f'id=redirect-search :: {tool} needle < {source}')
    assert rc == 0
    row = rows[0]
    assert Path(row['view']['path']).read_text().rstrip('\n') == 'title: needle'
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('suffix', ['', '\n'])
def test_preview_head_tail_counts_physical_lines(suffix):
    from multi_cli.plugins._generic import preview
    text = '\n'.join(f'L{i}' for i in range(10)) + suffix
    cfg = {'preview_min_lines': 3, 'preview_head': 2, 'preview_tail': 2}
    result = preview(text, cfg)
    assert result.split('\n') == ['L0', 'L1', '… [6 lines omitted · 2+2 shown]', 'L8', 'L9']


def test_preview_does_not_count_terminal_newline_at_threshold():
    from multi_cli.plugins._generic import preview
    cfg = {'preview_min_lines': 3, 'preview_head': 1, 'preview_tail': 1}
    assert preview('one\ntwo\nthree\n', cfg) is None
    assert preview('', {'preview_min_lines': 0, 'preview_head': 0, 'preview_tail': 0}) is None


def test_preview_zero_tail_and_genuine_final_blank_line():
    from multi_cli.plugins._generic import preview
    cfg = {'preview_min_lines': 2, 'preview_head': 1, 'preview_tail': 0}
    assert preview('one\ntwo\nthree\n', cfg) == 'one\n… [2 lines omitted · 1+0 shown]'
    cfg['preview_tail'] = 1
    assert preview('one\ntwo\nthree\n\n', cfg) == 'one\n… [2 lines omitted · 1+1 shown]\n'


def test_read_preview_includes_requested_last_lines(capsys, cfg_factory, tmp_path):
    source = tmp_path / 'read-preview.txt'
    source.write_text(''.join(f'line-{i}\n' for i in range(10)))
    cfg_factory({'preview_min_lines': 3, 'preview_head': 2, 'preview_tail': 2})
    rc, rows = call(capsys, '--read', f'id=last-lines :: {source} +1 10')
    assert rc == 0
    row = rows[0]
    view = Path(row['view']['path']).read_text()
    assert '6 lines omitted · 2+2 shown' in view
    assert 'line-8\nline-9' in view
    assert Path(row['read']['path']).read_bytes() == source.read_bytes()


def test_command_preview_includes_requested_last_lines():
    from multi_cli.plugins import process
    raw = ''.join(f'line-{i}\n' for i in range(10))
    row = process({'id': 'preview-last-lines', 'cmd': 'unrecognized', 'status': 'ok', 'exit': 0,
                   'stdout': store.spill('preview-last-lines', 'stdout', raw),
                   'stderr': store.spill('preview-last-lines', 'stderr', '')},
                  {'preview_min_lines': 3, 'preview_head': 2, 'preview_tail': 2, 'ratio_gate': 100})
    view = Path(row['view']['path']).read_text()
    assert '6 lines omitted · 2+2 shown' in view
    assert 'line-8\nline-9' in view
    assert Path(row['stdout']['path']).read_text() == raw


@pytest.mark.parametrize('suffix', ['', '\n'])
def test_line_ops_head_tail_counts_real_lines(suffix):
    text = '\n'.join(f'L{i}' for i in range(10)) + suffix
    assert _line_ops(text, {'head': 2, 'tail': 2}) == (
        'L0\nL1\n… [6 lines omitted]\nL8\nL9')


def test_line_ops_head_tail_no_cut_keeps_lines():
    # C3: head_tail не возвращает терминатор, но и не режет строки.
    for text in ('', 'a\n', 'a\n\n', 'a\nb'):
        out = _line_ops(text, {'head': 3, 'tail': 2})
        assert out.splitlines() == text.rstrip('\n').splitlines()
        assert not out.endswith('\n\n')


def test_line_ops_head_tail_with_dedup_and_real_empty_line():
    out = _line_ops('x\nx\ny\n\n', {'dedup': True, 'head': 1, 'tail': 1})
    assert out == 'x ×2\n… [1 lines omitted]\n'


def test_line_ops_head_tail_with_group_and_real_empty_line():
    out = _line_ops('a:yes\n\n', {'group_by': r'^([^:]+):', 'head': 1, 'tail': 1})
    assert out == 'a (1)\n… [1 lines omitted]\nother (1 unmatched)'


@pytest.mark.parametrize('text,ops,expected', [
    ('x\nx\n\n', {'dedup': True}, 'x ×2\n\n'),
    ('x\n', {'aggregate': {'all': '^'}}, 'all: 1'),
    ('', {'aggregate': {'all': '^'}}, 'all: 0'),
    ('a:one\n\n', {'keep_lines': ['^$'], 'group_by': '^([^:]+):'}, 'other (1 unmatched)\n'),
    ('a:one\n\n', {'keep_lines': ['^$'], 'dedup': True, 'group_by': '^([^:]+):'}, 'other (1 unmatched)\n'),
    ('a\n\n', {'regex_extract': '^$'}, '\n'),
])
def test_line_ops_excludes_terminal_sentinel_before_all_operations(text, ops, expected):
    assert _line_ops(text, ops) == expected


def test_line_ops_invalid_group_regex_preserves_terminator():
    # C3: group_by с битым шаблоном не меняет текст; head_tail без cut
    # лишь снимает терминатор.
    assert _line_ops('a\nb\n', {'group_by': '['}) == 'a\nb\n'
    assert _line_ops('a\nb\n', {'group_by': '[', 'head': 5, 'tail': 5}) == 'a\nb'


def test_offline_npx_jest_audit_requires_both_executables(tmp_path):
    from scripts.audit_availability import missing_plugin_tool
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    def add(name):
        exe = bindir / name
        exe.write_text('#!/bin/sh\nexit 0\n')
        exe.chmod(0o755)
    add('npx')
    assert missing_plugin_tool('test/jest-npx', 'npx', str(bindir)) == 'jest'
    add('jest')
    assert missing_plugin_tool('test/jest-npx', 'npx', str(bindir)) is None
    assert missing_plugin_tool('test/jest', 'jest', str(bindir)) is None
    assert missing_plugin_tool('lint/ruff', 'ruff', str(bindir)) == 'ruff'
    (bindir / 'npx').unlink()
    assert missing_plugin_tool('test/jest-npx', 'npx', str(bindir)) == 'npx'


def test_group_by_separates_unmatched_from_real_other_key():
    text = 'other: first\nline with no delimiter\nother: second\n'
    out = _line_ops(text, {'group_by': r'^([^:]+):'})
    assert out.split('\n') == [
        'other (2)', 'other: first', 'other: second',
        'other (1 unmatched)', 'line with no delimiter',
    ]


def test_group_by_optional_capture_does_not_make_false_none_group():
    text = 'file: first\nplain\nfile: second\n'
    out = _line_ops(text, {'group_by': r'^(?:(\w+):)?'})
    assert out.split('\n') == [
        'file (2)', 'file: first', 'file: second',
        'other (1 unmatched)', 'plain',
    ]


def test_regex_extract_optional_capture_uses_whole_match_when_missing():
    text = 'key=value\nstandalone\nkey=last\n'
    assert _line_ops(text, {'regex_extract': r'^(?:key=(\w+)|standalone)$'}) == (
        'value\nstandalone\nlast\n')


@pytest.mark.parametrize('text,limit,prefix', [
    ('éclair', 1, ''), ('éclair', 2, 'é'),
    ('ab€rest', 3, 'ab'), ('ab€rest', 5, 'ab€'),
    ('a🙂end', 3, 'a'), ('a🙂end', 5, 'a🙂'),
])
def test_line_ops_truncate_bytes_keeps_complete_utf8_prefix(text, limit, prefix):
    result = _line_ops(text, {'truncate_bytes': limit})
    assert result == prefix + '\n…[bytes cut]'
    assert len(prefix.encode('utf-8')) <= limit
    assert text.startswith(prefix) and '\ufffd' not in result


def test_line_ops_truncate_bytes_keeps_literal_replacement_character():
    assert _line_ops('\ufffd🙂', {'truncate_bytes': 4}) == '\ufffd\n…[bytes cut]'


@pytest.mark.parametrize('name,cmd', [
    ('build/curl', 'curl -- file:///tmp/anything'),
    ('build/curl', "curl '--' file:///tmp/anything"),
    ('build/npm-install', 'npm install -- local-package'),
])
def test_builtin_defaults_do_not_cross_end_of_options(name, cmd):
    from multi_cli.plugins import _pre, _pyplugin
    _pyplugin._ensure_loaded()
    cls = next(c for c in _pyplugin.PLUGINS.values() if c.name == name)
    manifest = {'name': name, 'defaults': getattr(cls, 'defaults', None),
                'inject': getattr(cls, 'inject', None), 'env': getattr(cls, 'env', None)}
    out, applied = _pre.rewrite(cmd, manifest)
    assert out == cmd
    assert 'skipped_args:end_of_options' in applied
    assert not any(item.startswith('defaults:') for item in applied)


def test_external_inject_and_defaults_do_not_cross_end_of_options():
    from multi_cli.plugins import _pre
    manifest = {'name':'example', 'inject':{'args':['--json']},
                'defaults':{'args':['--quiet']}, 'env':{'DEMO':'ok'}}
    command = 'demo -- literal'
    rewritten, applied = _pre.rewrite(command, manifest)
    assert rewritten == 'DEMO=ok ' + command
    assert 'skipped_args:end_of_options' in applied
    assert not any(item.startswith(('inject:', 'defaults:')) for item in applied)
    rewritten, applied = _pre.rewrite('demo --style=--', manifest)
    assert '--json' in rewritten and '--quiet' in rewritten
    assert 'skipped_args:end_of_options' not in applied


def test_curl_end_of_options_reaches_executable_unchanged(capsys, monkeypatch, tmp_path):
    import os
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    fake = bindir / 'curl'
    fake.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ['PATH'])
    cmd = 'curl -- file:///tmp/anything'
    rc, rows = call(capsys, '--cmd', 'id=curl-separator :: ' + cmd)
    assert rc == 0 and rows[0]['cmd_executed'] == cmd
    assert json.loads(Path(rows[0]['stdout']['path']).read_text()) == ['--', 'file:///tmp/anything']
    assert 'skipped_args:end_of_options' in rows[0]['processing']['applied']


@pytest.mark.parametrize('channel', ['stdout', 'stderr'])
@pytest.mark.parametrize('change', ['missing', 'changed'])
@pytest.mark.parametrize('filtered', [False, True])
def test_normal_engine_rejects_missing_or_changed_hashed_command_spill(channel, change, filtered):
    from multi_cli.plugins import process
    ident = 'verified-command'
    row = {'id': ident, 'cmd': 'pytest -q', 'status': 'error', 'exit': 1,
           'stdout': store.spill(ident, 'stdout', 'KEEP original\n'),
           'stderr': store.spill(ident, 'stderr', 'ERROR original\n')}
    if filtered:
        row['filter_expr'] = '|KEEP'
    target = Path(row[channel]['path'])
    if change == 'missing':
        target.unlink()
    else:
        target.write_text('KEEP forged ERROR fake\n')
    result = process(row, {})
    assert result['processing']['state'] == 'failed_fail_open'
    assert result['source_error'] and result['sidecar_error'] and 'errors' not in result
    if filtered and channel == 'stderr':
        assert Path(result['view']['path']).read_text() == 'KEEP original'
    else:
        assert 'view' not in result
        if filtered:
            assert result['filter_error']


@pytest.mark.parametrize('change', ['missing', 'changed'])
@pytest.mark.parametrize('filtered', [False, True])
def test_normal_engine_rejects_missing_or_changed_hashed_read_spill(change, filtered):
    from multi_cli.plugins import process
    ident = 'verified-read'
    meta = store.spill(ident, 'read', 'KEEP original\n')
    row = {'id':ident, 'cmd':'example', 'status':'ok', 'exit':0,
           'read':meta, 'offset':1, 'limit':100, 'total_lines':1}
    if filtered:
        row['filter_expr'] = '|KEEP'
    target = Path(meta['path'])
    if change == 'missing':
        target.unlink()
    else:
        target.write_text('KEEP forged\n')
    result = process(row, {})
    assert result['processing']['state'] == 'failed_fail_open'
    assert result['source_error'] and 'view' not in result
    if filtered:
        assert result['filter_error']


def test_source_integrity_error_suppresses_unverified_preview_and_full(capsys, monkeypatch, tmp_path):
    path = tmp_path / 'changed'
    path.write_text('unverified content\n')
    row = {'id':'broken', 'status':'ok', 'exit':0, 'ms':0,
           'stdout': {'path':str(path)}, 'stderr': {'path':str(path)},
           'source_error':'command spill unavailable or changed; view not verified'}
    assert executor._inline_preview(row, {}) is None
    monkeypatch.setattr(executor, '_run_cmd', lambda *a, **kw: dict(row))
    rc, rows = call(capsys, '--detail', 'full', '--cmd', 'id=broken :: echo ignored')
    assert rc == 1 and rows[0]['source_error'] and rows[0]['full_error']
    assert 'stdout_text' not in rows[0] and 'stderr_text' not in rows[0]


def test_expand_defaults_to_byte_exact_and_text_is_explicit(capfdbinary, tmp_path):
    source = tmp_path / 'binary-source'
    payload = b'\xff\x00A\r\n'
    source.write_bytes(payload)
    assert executor.main(['--raw', '--cmd', f'id=exact-output :: cat {source}']) == 0
    capfdbinary.readouterr()
    assert executor.main(['--expand', 'exact-output']) == 0
    assert capfdbinary.readouterr().out == payload
    assert executor.main(['--expand', 'exact-output', '--text']) == 0
    assert capfdbinary.readouterr().out == '\ufffd\x00A\r\n'.encode('utf-8')
    assert executor.main(['--read', f'id=exact-binary :: {source}']) == 0
    capfdbinary.readouterr()
    assert executor.main(['--expand', 'exact-binary']) == 0
    assert capfdbinary.readouterr().out == payload


def test_expand_text_and_bytes_flags_are_exclusive(capsys):
    assert executor.main(['--text', '--cmd', 'id=x :: echo no']) == 2
    assert '--text requires --expand' in capsys.readouterr().out
    assert executor.main(['--expand', 'x', '--text', '--bytes']) == 2
    assert 'cannot combine' in capsys.readouterr().out


def test_expand_default_exact_for_dedup_and_view(capfdbinary):
    assert executor.main(['--cmd', 'id=exact-ref-a :: printf duplicate',
                          '--cmd', 'id=exact-ref-b :: printf duplicate']) == 0
    capfdbinary.readouterr()
    ref = json.loads((store.day_dir() / 'exact-ref-b.ref').read_text())
    assert executor.main(['--expand', 'exact-ref-b']) == 0
    assert capfdbinary.readouterr().out == b'duplicate'
    if ref.get('view_sha256'):
        assert executor.main(['--expand', 'exact-ref-b', '--view']) == 0
        assert capfdbinary.readouterr().out == store.object_path(ref['view_sha256']).read_bytes()


def test_expand_text_works_without_binary_stdout(capsys, monkeypatch):
    import io
    store.spill('text-only', 'stdout', b'bad\xff')
    output = io.StringIO()
    monkeypatch.setattr(executor.sys, 'stdout', output)
    assert executor.main(['--expand', 'text-only', '--text']) == 0
    assert output.getvalue() == 'bad\ufffd'
    output.seek(0)
    output.truncate()
    assert executor.main(['--expand', 'text-only']) == 2
    assert 'binary stdout is unavailable' in output.getvalue()


@pytest.mark.parametrize('tool', ['grep', 'rg'])
@pytest.mark.parametrize('case', ['pattern-flag', 'colon-filename', 'filename-only', 'colon-content'])
def test_search_group_requires_unambiguous_filename_and_number(capsys, tmp_path, tool, case):
    import shlex, shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    name = 'part:3:code.txt' if case == 'colon-filename' else 'normal.txt'
    source = tmp_path / name
    source.write_text(('title:42: needle\n' if case == 'colon-content' else 'title: needle\n')
                      if case in ('pattern-flag', 'colon-content') else 'needle\n')
    opts = {'pattern-flag': '-e needle', 'colon-filename': '-nH needle',
            'filename-only': '-H needle', 'colon-content': '-nH needle'}[case]
    rc, rows = call(capsys, '--cmd', f'id=ambiguous-search :: {tool} {opts} {shlex.quote(str(source))}')
    assert rc == 0
    row = rows[0]
    raw = Path(row['stdout']['path']).read_text()
    view = Path(row['view']['path']).read_text()
    assert view.rstrip('\n') == raw.rstrip('\n')
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('tokens,text,allowed', [
    (['grep', '--line-number', '--with-filename', 'hit', 'file'], 'file:1:hit', True),
    (['rg', '-nH', 'hit', 'file'], 'file:1:time: value', True),
    (['grep', '-rnH', 'hit', '.'], 'file:1:hit', False),
    (['grep', '-rnH', 'hit', 'file'], 'file:1:hit', True),
    (['grep', '-nH', '--', '-hit', 'file'], 'file:1:-hit', True),
    (['rg', '-nHr', 'replacement', 'hit', 'file'], 'file:1:hit', False),
    (['rg', '-nHE', 'utf-8', 'hit', 'file'], 'file:1:hit', False),
    (['grep', '-nH', 'hit', '-h'], 'title:1:hit', False),
    (['grep', '-nH', 'hit', '*.txt'], 'title:1:hit', False),
    (['grep', '-nH'], 'file:1:hit', False),
    (['grep', '-nH', 'hit', 'file'], '', False),
    (['grep', '-nH', 'hit', 'file'], 'file:1:2:hit', False),
    (['grep', '-nH', 'hit'], 'file:1:hit', False),
    (['grep', '-nH', '--', 'hit', '-'], '(standard input):1:hit', False),
    (['grep', '-nH', 'hit', 'other'], 'file:1:hit', False),
    (['grep', '-nH', 'hit', 'part:name'], 'part:1:hit', False),
])
def test_search_group_provenance_conservative_switches(tokens, text, allowed):
    from multi_cli.plugins._engine import _unambiguous_search_groups
    assert _unambiguous_search_groups(tokens, text, ' '.join(tokens)) is allowed


@pytest.mark.parametrize('tool', ['grep', 'rg'])
def test_search_groups_colon_text_when_filename_boundary_is_unique(capsys, tmp_path, tool):
    import shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    source = tmp_path / 'source.txt'
    source.write_text('key: needle\n')
    rc, rows = call(capsys, '--cmd', f'id=safe-search :: {tool} -nH needle {source}')
    assert rc == 0
    row = rows[0]
    assert f'{source} (1)' in Path(row['view']['path']).read_text()
    assert 'search_group_ambiguous' not in row['processing']['applied']


@pytest.mark.parametrize('subcommand', ['view 42', 'diff 42', 'checks 42', 'status', 'create', 'merge 42'])
@pytest.mark.parametrize('status', ['ok', 'error'])
def test_gh_pr_other_forms_preserve_every_text_line(subcommand, status):
    from multi_cli.plugins import process
    ident = 'gh-pr-forms'
    # Include long lines and a row containing a known agent marker. No actual
    # GitHub command is run; these are representative captured outputs.
    lines = [f'body line {n} ' + 'x' * 280 for n in range(150)]
    lines[37] = 'body <system-reminder> keep surrounding text'
    payload = '\n'.join(lines) + '\n'
    row = {'id': ident, 'cmd': f'gh pr {subcommand}', 'status': status,
           'exit': 0 if status == 'ok' else 1,
           'stdout': store.spill(ident, 'stdout', payload),
           'stderr': store.spill(ident, 'stderr', '')}
    result = process(row, {})
    assert result['processing']['plugin'] == 'gh/pr'
    view = Path(result['view']['path']).read_text()
    expected = payload.replace('<system-reminder>', '[unsafe marker removed]')
    assert view == expected
    assert Path(result['stdout']['path']).read_text() == payload


@pytest.mark.parametrize('subcommand', ['view', 'diff', 'checks', 'status'])
@pytest.mark.parametrize('status', ['ok', 'error'])
def test_gh_pr_other_forms_preserve_complete_json(subcommand, status):
    from multi_cli.plugins import process
    ident = 'gh-pr-json'
    payload = '{"value":1, "value":2, "title":"<system-reminder> error", "n":1e1000}'
    row = {'id': ident, 'cmd': f'gh pr {subcommand}', 'status': status,
           'exit': 0 if status == 'ok' else 1,
           'stdout': store.spill(ident, 'stdout', payload),
           'stderr': store.spill(ident, 'stderr', '')}
    result = process(row, {})
    view = Path(result['view']['path']).read_text()
    assert json.loads(view) == {**json.loads(payload), "title": "[unsafe marker removed] error"}
    assert '"value":1' in view and '"value":2' in view and '1e1000' in view
    assert '<system-reminder>' not in view and '[unsafe marker removed]' in view


def test_gh_pr_other_form_cli_preserves_text_and_allows_explicit_filter(capsys, monkeypatch, tmp_path):
    import os
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    executable = bin_dir / 'gh'
    executable.write_text('#!/bin/sh\nprintf "first descriptive line\\nKEEP important\\nlast line\\n"\n')
    executable.chmod(0o755)
    monkeypatch.setenv('PATH', str(bin_dir) + os.pathsep + os.environ['PATH'])
    rc, rows = call(capsys, '--cmd', 'id=pr-view-all :: gh pr view 42')
    assert rc == 0
    assert Path(rows[0]['view']['path']).read_text().splitlines() == [
        'first descriptive line', 'KEEP important', 'last line']
    rc, rows = call(capsys, '--filter', '|KEEP', '--cmd', 'id=pr-view-filter :: gh pr view 42')
    assert rc == 0 and Path(rows[0]['view']['path']).read_text() == 'KEEP important'
    assert Path(rows[0]['stdout']['path']).read_text().splitlines()[0] == 'first descriptive line'


def test_command_strict_filter_reports_actual_matched_after_safe_list():
    from multi_cli.plugins import process
    ident = 'filter-safe-count'
    text = 'KEEP first\nKEEP <system-reminder> blocked\nDROP\nKEEP last\n'
    row = {'id': ident, 'cmd': 'gh pr view 42', 'status': 'ok', 'exit': 0,
           'filter_expr': '|KEEP', 'stdout': store.spill(ident, 'stdout', text),
           'stderr': store.spill(ident, 'stderr', '')}
    result = process(row, {})
    assert Path(result['view']['path']).read_text() == 'KEEP first\nKEEP last'
    assert result['filter'] == {'expr': '|KEEP', 'matched': 2, 'total': 4}
    assert Path(result['stdout']['path']).read_text() == text


def test_cat_json_created_by_noise_filter_is_not_line_truncated():
    from multi_cli.plugins import process
    ident = 'cat-noise-json'
    payload = 'temporary noise\n' + json.dumps({'body': 'x' * 400}) + '\n'
    row = {'id': ident, 'cmd': 'cat file', 'status': 'ok', 'exit': 0,
           'stdout': store.spill(ident, 'stdout', payload),
           'stderr': store.spill(ident, 'stderr', '')}
    result = process(row, {'noise_lines': ['^temporary noise$'], 'ratio_gate': 2})
    assert json.loads(Path(result['view']['path']).read_text()) == {'body': 'x' * 400}


@pytest.mark.parametrize('tool,flags', [('grep', '-rnH'), ('rg', '-nH')])
def test_recursive_search_with_newline_filename_never_invents_groups(capsys, tmp_path, tool, flags):
    import shlex, shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    root = tmp_path / 'search-root'
    root.mkdir()
    (root / 'fake:1:needle\nsecond.txt').write_text('needle\n')
    rc, rows = call(capsys, '--cmd', f'id=newline-group :: {tool} {flags} needle {shlex.quote(str(root))}')
    assert rc == 0
    row = rows[0]
    assert Path(row['view']['path']).read_text().rstrip('\n') == Path(row['stdout']['path']).read_text().rstrip('\n')
    assert 'search_group_ambiguous' in row['processing']['applied']


@pytest.mark.parametrize('tool', ['grep', 'rg'])
def test_search_groups_only_explicit_file_labels(capsys, tmp_path, tool):
    import shlex, shutil
    if not shutil.which(tool):
        pytest.skip(f'{tool} unavailable')
    first = tmp_path / 'one.txt'
    second = tmp_path / 'two.txt'
    first.write_text('needle first\nneedle second\n')
    second.write_text('needle third\n')
    command = f'{tool} -nH needle {shlex.quote(str(first))} {shlex.quote(str(second))}'
    rc, rows = call(capsys, '--cmd', f'id=group-explicit :: {command}')
    assert rc == 0
    view = Path(rows[0]['view']['path']).read_text()
    assert f'{first} (2)' in view and f'{second} (1)' in view
    assert 'search_group_ambiguous' not in rows[0]['processing']['applied']


def test_read_window_sidecar_indexes_middle_criticals(capsys, tmp_path):
    f = tmp_path / "big.txt"
    lines = [f"line {i}" for i in range(300)]
    lines[149] = "LINE150 the backup failed badly"
    lines[150] = "ERROR: prefix diagnostic at 151"
    f.write_text("\n".join(lines) + "\n")
    rc, rows = call(capsys, '--read', f'id=rw :: {f} +1 300')
    assert rc == 0
    err_text = Path(rows[0]['errors']['file']).read_text()
    assert 'backup failed badly' in err_text
    assert 'prefix diagnostic' in err_text


def test_cat_criticals_beyond_recovery_cap_in_sidecar():
    from multi_cli.plugins import process
    body = "\n".join(
        (f"operation failed number {i}" if 120 <= i <= 144 else f"line {i}")
        for i in range(300)) + "\n"
    row = process({'id': 'catbig', 'cmd': 'cat f.txt', 'status': 'ok', 'exit': 0,
                   'stdout': store.spill('catbig', 'stdout', body),
                   'stderr': store.spill('catbig', 'stderr', ''), 'attrs': {}}, {})
    err_text = Path(row['errors']['file']).read_text()
    assert 'operation failed number 143' in err_text


def test_rust_stderr_marker_when_cut_drops_early_line():
    """Строка stderr до маркера cut теряется трансформом — движок добавляет её с маркером."""
    from multi_cli.plugins import process
    ident = 'rust-marker-851'
    stderr = store.spill(ident, 'stderr', 'note: early line dropped by cut\nerror[E0308]: boom\n')
    row = process({'id': ident, 'cmd': 'cargo build', 'status': 'error', 'exit': 1,
                   'stdout': store.spill(ident, 'stdout', '   Compiling x v0.1.0\n'),
                   'stderr': stderr}, {})
    assert 'stderr_diagnostics' in row['processing']['applied']
    view = Path(row['view']['path']).read_text()
    assert '[multi-cli] stderr:' in view
    assert 'note: early line dropped by cut' in view

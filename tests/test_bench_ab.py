import hashlib
import json
from pathlib import Path

import pytest

from multi_cli import bench, bench_ab


def row(tmp_path, name, out=b'fact\n', err=b'', view=None, exit=0, applied=()):
    def file(channel, data):
        path=tmp_path/f'{name}-{channel}'; path.write_bytes(data)
        return {'path':str(path),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    result={'stdout':file('out',out),'stderr':file('err',err),
            'exit':exit,'timeout':False,'processing':{'applied':list(applied)}}
    if view is not None:
        result['view']=file('view',view)
    return result


def test_ab_real_command_and_expected_error(tmp_path,capsys):
    tasks=tmp_path/'tasks.json'; tasks.write_text(json.dumps([
        {'id':'ok','cmd':'printf fact','must_preserve':['fact']},
        {'id':'fail','cmd':'printf fail; exit 3','must_preserve':['fail'],'expected_exit':3}]))
    assert bench.main([str(tasks),'--ab','--runs','2'])==0
    report=json.loads(capsys.readouterr().out)
    assert report['passed']==4 and report['trials']==4 and report['tool_calls']==8
    assert report['success_rate']==1 and report['cost_per_success'] is not None


def test_ab_gates_detect_loss_and_changes(monkeypatch,tmp_path):
    raw=row(tmp_path,'raw',out=b'fact\n',err=b'warning\n')
    processed=row(tmp_path,'with',out=b'changed\n',err=b'different\n',view=b'nope',exit=1,applied=['preview'])
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    report=bench_ab.run_ab([{'id':'x','cmd':'x','must_preserve':['fact']}],cfg={})
    result=report['results'][0]
    assert not result['ok'] and result['missing_view']==['fact']
    assert all(not result['gates'][key] for key in ('exit_parity','stdout_parity','stderr_parity','stderr_visible','truncation_marker'))
    assert report['cost_per_success'] is None


def test_ab_savings_gate_and_marker(monkeypatch,tmp_path):
    raw=row(tmp_path,'raw',out=b'fact\n'*1000)
    processed=row(tmp_path,'with',out=b'fact\n'*1000,view=b'fact\n... [lines omitted]',applied=['preview'])
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x','must_preserve':['fact']}],cfg={},large_tokens=1)
    assert result['passed']==1 and all(result['results'][0]['gates'].values())
    raw=row(tmp_path,'raw2',out=b'fact\n'*1000)
    processed=row(tmp_path,'with2',out=b'fact\n'*1000)
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x'}],cfg={},large_tokens=1)
    assert not result['results'][0]['gates']['large_savings']


def test_ab_missing_or_corrupt_files(monkeypatch,tmp_path):
    raw=row(tmp_path,'raw'); processed=row(tmp_path,'with',view=b'fact')
    Path(raw['stdout']['path']).unlink(); processed['view']['bytes']=999
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x','must_preserve':['fact']}],cfg={})
    assert not result['results'][0]['gates']['raw_integrity']
    assert result['raw_cost_per_success'] is None
    assert bench_ab._channel({},'stdout')==(b'',False)
    assert bench_ab._presented({'view':{'path':'/nonexistent'}},b'',b'')==(b'',False)
    wrong=row(tmp_path,'wrong'); wrong['stdout']['sha256']='bad'
    assert not bench_ab._channel(wrong,'stdout')[1]


@pytest.mark.parametrize('args',[
    ['--ab','--baseline','x'],['--runs','2'],['--ab','--runs','0'],
    ['--ab','--runs','101'],['--ab','--ab'],['--ab','--runs','bad'],['--baseline']])
def test_ab_bad_options_rejected_before_execution(args,tmp_path,capsys,monkeypatch):
    f=tmp_path/'tasks'; f.write_text('[{"cmd":"printf x"}]')
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:pytest.fail('must not execute'))
    assert bench.main([str(f),*args])==2
    assert 'error' in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('expected',[True,-1,256,'1'])
def test_ab_rejects_invalid_expected_exit(tmp_path,capsys,expected):
    f=tmp_path/'tasks'; f.write_text(json.dumps([{'cmd':'echo x','expected_exit':expected}]))
    assert bench.main([str(f),'--ab'])==2
    assert 'expected_exit' in json.loads(capsys.readouterr().out)['error']


def test_ab_facts_cannot_span_channels(monkeypatch,tmp_path):
    raw=row(tmp_path,'rawsplit',out=b'hel',err=b'lo')
    processed=row(tmp_path,'withsplit',out=b'hel',err=b'lo')
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x','must_preserve':['hello']}],cfg={})
    assert result['results'][0]['missing_raw']==['hello']
    assert result['results'][0]['missing_view']==['hello']


def test_single_mode_disables_dedup_and_honors_expected_failure():
    report=bench.run_tasks([
        {'id':'first','cmd':'printf fact','must_preserve':['fact']},
        {'id':'second','cmd':'printf fact','must_preserve':['fact']},
        {'id':'failure','cmd':'printf diagnostic; exit 3',
         'must_preserve':['diagnostic'],'expected_exit':3},
    ],{'dedup':{'enabled':True}})
    assert report['passed']==3 and all(result['ok'] for result in report['results'])


def test_ab_detects_same_length_view_corruption(monkeypatch,tmp_path):
    raw=row(tmp_path,'raw-same',out=b'fact\n')
    processed=row(tmp_path,'processed-same',out=b'fact\n',view=b'fact\nxxx')
    Path(processed['view']['path']).write_bytes(b'fact\nyyy')
    assert bench_ab._presented(processed,b'',b'')[1] is False
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x','must_preserve':['fact']}],cfg={})
    assert result['passed']==0 and not result['results'][0]['gates']['view_integrity']
    assert result['results'][0]['gates']['raw_integrity']
    assert result['results'][0]['missing_view']==[]


def test_ab_requires_view_hash(tmp_path):
    path=tmp_path/'view'; path.write_bytes(b'fact')
    content, valid=bench_ab._presented({'view':{'path':str(path),'bytes':4}},b'',b'')
    assert content==b'' and not valid


def test_single_bench_does_not_overwrite_existing_results(tmp_path):
    from multi_cli import store
    previous=store.spill('important','stdout','preserve me')
    report=bench.run_tasks([{'id':'important','cmd':'printf fact','must_preserve':['fact']}],cfg={})
    assert report['passed']==1 and report['results'][0]['id']=='important'
    assert Path(previous['path']).read_text()=='preserve me'


@pytest.mark.parametrize('channel, corruption', [
    ('stdout','changed'), ('stderr','missing'), ('view','changed'),
    ('view','missing'), ('view','no_hash'), ('stdout','no_hash'),
])
def test_single_bench_rejects_unverifiable_output_even_without_facts(monkeypatch,tmp_path,channel,corruption):
    fake=row(tmp_path,'single-integrity',out=b'fact',err=b'warn',view=b'fact')
    fake['status']='ok'
    if corruption=='changed':
        Path(fake[channel]['path']).write_bytes(b'xxxx')
    elif corruption=='missing':
        Path(fake[channel]['path']).unlink()
    else:
        del fake[channel]['sha256']
    monkeypatch.setattr(bench.exec_mod,'_run_cmd',lambda *a,**kw:fake)
    result=bench.run_tasks([{'cmd':'x'}],cfg={})
    assert result['passed']==0 and not result['results'][0]['ok']
    assert not result['results'][0]['gates']['view_integrity' if channel=='view' else 'raw_integrity']
    assert result['cost_per_success'] is None


def test_benchmarks_fail_closed_on_filter_error(monkeypatch,tmp_path):
    raw=row(tmp_path,'filter-raw',out=b'fact')
    processed=row(tmp_path,'filter-error',out=b'fact')
    processed.update({'status':'ok','filter_error':'filtered view unavailable; raw is unfiltered'})
    monkeypatch.setattr(bench.exec_mod,'_run_cmd',lambda *a,**kw:processed)
    single=bench.run_tasks([{'cmd':'x','must_preserve':['fact']}],cfg={})
    assert single['passed']==0 and single['results'][0]['missing']==['fact']
    assert not single['results'][0]['gates']['view_integrity']
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    ab=bench_ab.run_ab([{'cmd':'x','must_preserve':['fact']}],cfg={})
    assert ab['passed']==0 and ab['results'][0]['missing_view']==['fact']
    assert not ab['results'][0]['gates']['view_integrity']


@pytest.mark.parametrize('mode',[[],['--ab']])
@pytest.mark.parametrize('bad_fact',['',None,5])
def test_empty_or_invalid_fact_rejected_before_any_command(mode,bad_fact,tmp_path,capsys,monkeypatch):
    marker=tmp_path/'marker'
    tasks=tmp_path/'tasks.json'; tasks.write_text(json.dumps([
        {'cmd':f'touch {marker}'}, {'cmd':'printf ok','must_preserve':[bad_fact]}]))
    assert bench.main([str(tasks),*mode])==2
    assert 'must_preserve' in json.loads(capsys.readouterr().out)['error']
    assert not marker.exists()


@pytest.mark.parametrize('runner',[bench.run_tasks,bench_ab.run_ab])
@pytest.mark.parametrize('tasks',[
    [], [{'cmd':'ok'},{'cmd':'x','must_preserve':['']}],
    [{'cmd':'x','expected_exit':True}], [{'cmd':'x','id':'same'},{'cmd':'x','id':'same'}],
])
def test_direct_benchmark_entry_points_preflight_all_tasks(runner,tasks,monkeypatch):
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:pytest.fail('must not execute'))
    with pytest.raises(ValueError): runner(tasks,cfg={})


@pytest.mark.parametrize('runs',[0,101,True,1.5])
def test_direct_ab_rejects_invalid_runs_before_execution(runs,monkeypatch):
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:pytest.fail('must not execute'))
    with pytest.raises(ValueError): bench_ab.run_ab([{'cmd':'x'}],runs,cfg={})


def test_benchmark_reports_fact_checks_for_both_modes():
    tasks=[{'id':'with','cmd':'printf fact','must_preserve':['fact']},
           {'id':'without','cmd':'printf other','must_preserve':[]}]
    for report in (bench.run_tasks(tasks,cfg={}),bench_ab.run_ab(tasks,cfg={})):
        assert report['passed']==2
        assert [result['facts_checked'] for result in report['results']]==[1,0]


def test_benchmark_facts_cannot_cross_artificial_channel_separator(monkeypatch,tmp_path):
    raw=row(tmp_path,'raw-fact-boundary',out=b'foo',err=b'bar')
    processed=row(tmp_path,'processed-fact-boundary',out=b'foo',err=b'bar')
    processed['status']='ok'
    task={'cmd':'x','must_preserve':['foo\nbar','bar']}
    monkeypatch.setattr(bench.exec_mod,'_run_cmd',lambda *a,**kw:processed)
    single=bench.run_tasks([task],cfg={})
    assert single['passed']==0 and single['results'][0]['missing']==['foo\nbar']
    queue=iter([raw,processed])
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    ab=bench_ab.run_ab([task],cfg={})
    assert ab['passed']==0
    assert ab['results'][0]['missing_raw']==['foo\nbar']
    assert ab['results'][0]['missing_view']==['foo\nbar']


def test_ab_parity_metadata_is_bounded_and_contains_no_output(monkeypatch,tmp_path):
    raw=row(tmp_path,'diag-raw',out=b'secret-abc',err=b'long')
    processed=row(tmp_path,'diag-with',out=b'secret-xyz',err=b'longer')
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x'}],cfg={})['results'][0]
    assert result['parity_details']=={
        'stdout':{'raw_bytes':10,'processed_bytes':10,'first_difference':7},
        'stderr':{'raw_bytes':4,'processed_bytes':6,'first_difference':4}}
    assert 'secret' not in json.dumps(result)
    assert not result['gates']['stdout_parity'] and not result['gates']['stderr_parity']


def test_ab_parity_metadata_omitted_if_channel_unverifiable(monkeypatch,tmp_path):
    raw=row(tmp_path,'bad-diag-raw',out=b'fact'); processed=row(tmp_path,'bad-diag-with',out=b'other')
    Path(raw['stdout']['path']).unlink()
    queue=iter([raw,processed]); monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    result=bench_ab.run_ab([{'cmd':'x'}],cfg={})['results'][0]
    assert not result['gates']['raw_integrity'] and 'parity_details' not in result


@pytest.mark.parametrize('bad_fact',[' ', '\t\n', '\u00a0'])
@pytest.mark.parametrize('mode',[[],['--ab']])
def test_whitespace_only_benchmark_fact_rejected_before_batch(bad_fact,mode,tmp_path,capsys):
    marker=tmp_path/'must-not-run'
    tasks=tmp_path/'tasks-whitespace.json'
    tasks.write_text(json.dumps([{'cmd':f'touch {marker}'},
                                 {'cmd':'printf ok','must_preserve':[bad_fact]}]))
    assert bench.main([str(tasks),*mode])==2
    assert 'must_preserve' in json.loads(capsys.readouterr().out)['error']
    assert not marker.exists()


@pytest.mark.parametrize('runner',[bench.run_tasks,bench_ab.run_ab])
def test_direct_bench_rejects_whitespace_fact_but_preserves_meaningful_spaces(runner):
    with pytest.raises(ValueError):
        runner([{'cmd':'printf ok','must_preserve':[' \t']}],cfg={})
    report=runner([{'cmd':"printf '  fact  '",'must_preserve':[' fact ']}],cfg={})
    assert report['passed']==1 and report['results'][0]['facts_checked']==1


@pytest.mark.parametrize('threshold',[-1,True,1.5,'1000',None,float('nan')])
def test_direct_ab_invalid_large_threshold_rejected_before_execution(threshold,monkeypatch):
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:pytest.fail('must not execute'))
    with pytest.raises(ValueError,match='large_tokens'):
        bench_ab.run_ab([{'cmd':'printf fact'}],cfg={},large_tokens=threshold)


def test_direct_ab_zero_large_threshold_is_valid(monkeypatch,tmp_path):
    raw=row(tmp_path,'threshold-raw',out=b'fact\n'*10)
    processed=row(tmp_path,'threshold-with',out=b'fact\n'*10,view=b'fact')
    queue=iter([raw,processed])
    monkeypatch.setattr(bench_ab.exec_mod,'_run_cmd',lambda *a,**kw:next(queue))
    report=bench_ab.run_ab([{'cmd':'x','must_preserve':['fact']}],cfg={},large_tokens=0)
    assert report['large_tokens_threshold']==0 and report['passed']==1


@pytest.mark.parametrize('has_view', [False, True])
def test_benchmarks_reject_source_error_even_if_spills_later_verify(monkeypatch, tmp_path, has_view):
    raw = row(tmp_path, 'raw-source-error', out=b'fact\n')
    processed = row(tmp_path, 'processed-source-error', out=b'fact\n',
                    view=b'fact\n' if has_view else None)
    processed.update({'status':'ok', 'source_error':'source was not verified'})
    monkeypatch.setattr(bench.exec_mod, '_run_cmd', lambda *a, **kw: processed)
    single = bench.run_tasks([{'cmd':'x', 'must_preserve':['fact']}], cfg={})
    assert single['passed'] == 0 and not single['results'][0]['gates']['view_integrity']
    assert single['results'][0]['missing'] == ['fact']
    queue = iter([raw, processed])
    monkeypatch.setattr(bench_ab.exec_mod, '_run_cmd', lambda *a, **kw: next(queue))
    ab = bench_ab.run_ab([{'cmd':'x', 'must_preserve':['fact']}], cfg={})
    assert ab['passed'] == 0 and not ab['results'][0]['gates']['view_integrity']
    assert ab['results'][0]['missing_view'] == ['fact']


def test_ab_rejects_raw_source_error_even_if_spills_later_verify(monkeypatch, tmp_path):
    raw = row(tmp_path, 'raw-error', out=b'fact\n')
    raw['source_error'] = 'raw source was not verified'
    processed = row(tmp_path, 'processed-good', out=b'fact\n')
    queue = iter([raw, processed])
    monkeypatch.setattr(bench_ab.exec_mod, '_run_cmd', lambda *a, **kw: next(queue))
    report = bench_ab.run_ab([{'cmd':'x', 'must_preserve':['fact']}], cfg={})
    assert report['passed'] == report['raw_passed'] == 0
    assert not report['results'][0]['gates']['raw_integrity']


def test_must_preserve_accepts_alternative_spellings(monkeypatch, tmp_path):
    """Факт может быть кортежем написаний: сырая сводка или counts ответа."""
    raw = row(tmp_path, 'raw', out=b'1 passed in 0.01s\n')
    processed = row(tmp_path, 'with', out=b'1 passed in 0.01s\n',
                    view=b'verdict: ok\ncounts: passed=1 failed=0\n')
    queue = iter([raw, processed])
    monkeypatch.setattr(bench_ab.exec_mod, '_run_cmd', lambda *a, **kw: next(queue))
    report = bench_ab.run_ab(
        [{'id': 'alt', 'cmd': 'x', 'must_preserve': [('1 passed', 'passed=1')]}], cfg={})
    assert report['passed'] == 1 and not report['results'][0]['missing_view']


def test_must_preserve_rejects_bad_alternatives():
    from multi_cli import bench_validation
    with pytest.raises(ValueError):
        bench_validation.validate_tasks(
            [{'id': 'bad', 'cmd': 'x', 'must_preserve': [('a', '')]}])

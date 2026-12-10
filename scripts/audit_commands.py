#!/usr/bin/env python3
"""Расширенный реальный аудит CLI. Никаких сетевых операций и изменений вне tmp."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile

if __package__:
    from .audit_availability import missing_plugin_tool
else:
    from audit_availability import missing_plugin_tool

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
items = []

def report(group, label, status, detail):
    items.append((group, label, status, str(detail)))

def test(group, label, func):
    try:
        detail = func()
        report(group, label, 'PASS', detail or '')
    except Exception as exc:
        report(group, label, 'FAIL', f'{type(exc).__name__}: {exc}')

def proc(args, *, cwd=None, env=None, input=None):
    p = subprocess.run(list(map(str, args)), cwd=cwd or tmp, env={**ENV, **(env or {})},
                       input=input, text=True, capture_output=True, timeout=45)
    return p

def call(mod, *args, **kw): return proc([PY, '-m', mod, *args], **kw)
def ex(*args, **kw): return call('multi_cli.exec', *args, **kw)
def search(*args, **kw): return call('multi_cli.search', *args, **kw)
def run(g, *args): return proc([g,*args])
def objects(p): return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
def rows(p): return [o for o in objects(p) if '_meta' not in o]
def getmeta(p): return next(o['_meta'] for o in objects(p) if '_meta' in o)
def expect(p, rc=0, cond=None):
    assert p.returncode == rc, f'rc={p.returncode}, ожидается {rc}; out={p.stdout[:260]!r}; err={p.stderr[:160]!r}'
    if cond is not None: assert cond(p), f'проверка содержимого не прошла; out={p.stdout[:500]!r}; err={p.stderr[:160]!r}'
    return f'rc={p.returncode}'
def cmd(id, command): return ['--cmd', f'id={id} :: {command}']
def read(id, spec): return ['--read', f'id={id} :: {spec}']
def content(row, key):
    path = (row.get(key) or {}).get('path')
    return Path(path).read_text(errors='replace') if path else ''
def q(x): return shlex.quote(str(x))

with tempfile.TemporaryDirectory(prefix='multi-audit-') as d:
    tmp=Path(d); tree=tmp/'tree'; tree.mkdir(); (tree/'sub').mkdir()
    (tree/'a.txt').write_text('before\nalpha: colon\nalpha\nomega\nALPHA\nafter\n')
    (tree/'sub'/'b.txt').write_text('alpha sub\n')
    long=tmp/'many.txt'; long.write_text(''.join(f'line {i}\n' for i in range(1,301)))
    config=tmp/'config.json'; config.write_text('{}')
    ENV={**os.environ, 'MULTI_CLI_CONFIG':str(config), 'MULTI_CLI_RESULTS':str(tmp/'spill'),
         'PYTHONPATH':str(ROOT), 'MULTI_CLI_HOOKS':'0', 'MULTI_CLI_ROW':'full',
         'PATH':os.pathsep.join([str(Path(PY).parent), str(ROOT/'.venv-rivals/cli-tools/node_modules/.bin'), str(ROOT/'.venv-rivals/rust/toolchain/bin'), str(ROOT/'.venv-rivals/go/node_modules/@ttsc/linux-x64/bin/go/bin'), os.environ.get('PATH','')]),
         'GIT_CONFIG_NOSYSTEM':'1', 'GIT_CONFIG_GLOBAL':str(tmp/'none'), 'GIT_TERMINAL_PROMPT':'0',
         'PIP_NO_INDEX':'1', 'npm_config_offline':'true', 'npm_config_update_notifier':'false',
         'CARGO_NET_OFFLINE':'true', 'CARGO_HOME':str(tmp/'cargo-home'), 'CARGO_TARGET_DIR':str(tmp/'cargo-target'),
         'GOPROXY':'off', 'GOSUMDB':'off', 'GOTOOLCHAIN':'local', 'GOCACHE':str(tmp/'go-cache')}
    repo=tmp/'repo'; repo.mkdir()
    for argv in [('init','-q'),('config','user.name','Smoke User'),('config','user.email','test@example.invalid')]:
        p=proc(['git',*argv],cwd=repo); assert p.returncode==0,p.stderr
    (repo/'tracked.txt').write_text('first\nsecond\n')
    for argv in [('add','tracked.txt'),('commit','-qm','initial')]:
        p=proc(['git',*argv],cwd=repo); assert p.returncode==0,p.stderr
    (repo/'tracked.txt').write_text('first\nchanged\n')
    cfg_no_dedup=tmp/'no-dedup.json'; cfg_no_dedup.write_text(json.dumps({'dedup':{'enabled':False}}))
    no_dedup={'MULTI_CLI_CONFIG':str(cfg_no_dedup)}

    # Exec: содержимое, побочные эффекты и отрицательные случаи.
    def dedup_stderr():
        p=ex(*cmd('st1','printf same'),*cmd('st2','printf same; printf WARNING >&2'))
        expect(p); rr=rows(p)
        assert content(rr[1],'stderr')=='WARNING', f'stderr второго вызова пропал: {rr[1].get("stderr")}'
    test('exec','E01 stdout dedup сохраняет stderr другого вызова',dedup_stderr)
    def collisions():
        p=ex(*cmd('a.b','echo first'),*cmd('a_b','echo second'),env=no_dedup)
        expect(p); rr=rows(p); a=content(rr[0],'stdout'); b=content(rr[1],'stdout')
        assert (a,b)==('first\n','second\n'),f'ожидались first/second; прочитаны {a!r}/{b!r}; пути {rr[0]["stdout"]["path"]}, {rr[1]["stdout"]["path"]}'
    test('exec','E02 разные id не перезаписывают файлы',collisions)
    def parallel_safety():
        marker=tmp/'parallel-marker'; p=ex('--mode','parallel',*cmd('par1',f'git status ; touch {q(marker)}'),cwd=repo)
        assert not marker.exists(),f'побочная команда выполнена; rc={p.returncode}'
    test('exec','E03 parallel allowlist не пропускает составную команду',parallel_safety)
    def dedup_stale_id():
        p1=ex(*cmd('stale1','printf original-unique-69231')); expect(p1)
        p2=ex(*cmd('stale1','printf changed-unique-69231')); expect(p2)
        p3=ex(*cmd('stale2','printf original-unique-69231')); expect(p3)
        row=rows(p3)[0]
        if row['stdout'].get('dup_of'):
            refer=tmp/'spill'/__import__('datetime').date.today().isoformat()/(row['stdout']['dup_of']+'.stdout')
            assert refer.is_file() and refer.read_text()=='original-unique-69231', f'ссылка на перезаписанный stdout: {refer.read_text() if refer.is_file() else "missing"!r}, row={row["stdout"]}'
        else: assert content(row,'stdout')=='original-unique-69231'
    test('exec','E30 dedup не ссылается на перезаписанный id',dedup_stale_id)
    def read_spaces():
        f=tmp/'with spaces.txt'; f.write_text('hello\n')
        p=ex(*read('space',f),env=no_dedup)
        expect(p,0,lambda p:content(rows(p)[0],'read')=='hello\n')
    test('exec','E04 --read файл с пробелом в пути',read_spaces)
    def read_fidelity():
        f=tmp/'no-final-newline.txt'; f.write_bytes(b'first\nlast')
        p=ex(*read('rnl',f),env=no_dedup); expect(p)
        assert content(rows(p)[0],'read')=='first\nlast',repr(content(rows(p)[0],'read'))
    test('exec','E05 --read без завершающего newline',read_fidelity)
    def filters_no_cross_cache():
        text='one\ntwo\nthree\n'; f=tmp/'filterdata'; f.write_text(text)
        p1=ex('--filter','|one',*cmd('flt1',f'cat {q(f)}')); p2=ex('--filter','|two',*cmd('flt2',f'cat {q(f)}'))
        expect(p1); expect(p2); a=content(rows(p1)[0],'view'); b=content(rows(p2)[0],'view')
        assert 'one' in a and 'two' in b and 'one' not in b, f'views: {a!r}/{b!r}'
    test('exec','E06 dedup учитывает --filter',filters_no_cross_cache)
    def metric_gain():
        p=ex('--gain',*cmd('gain0','printf abcdefghijklmnop'),env=no_dedup); expect(p)
        m=getmeta(p)['gain']; assert not m['saved'] or rows(p)[0].get('view'), f'экономия без view: {m}'
    test('exec','E07 gain без view',metric_gain)
    def attr_since():
        p=ex('--since','2100-01-01',*cmd('since1','git log --format=%s'),cwd=repo,env=no_dedup); expect(p)
        text=content(rows(p)[0],'view') or content(rows(p)[0],'stdout')
        assert 'initial' not in text, f'коммит старше заданной даты остался в результате: {text[:300]!r}'
    test('exec','E08 --since исключает старые git-коммиты',attr_since)
    def detail_full():
        p=ex('--detail','full',*cmd('full','printf detailmark'),env=no_dedup); expect(p)
        assert 'detailmark' in json.dumps(rows(p)[0]), f'полный вывод отсутствует: {rows(p)[0]}'
    test('exec','E09 --detail full содержит текст',detail_full)
    def invalid_spec():
        p=ex('--cmd','malformed',*cmd('valid','echo valid'),env=no_dedup)
        expect(p,2)
    test('exec','E10 неверный элемент пакета не теряется молча',invalid_spec)
    def timeout124():
        p=ex(*cmd('exit124','exit 124'),env=no_dedup); expect(p,1)
        assert not rows(p)[0]['timeout'], f'явный exit 124 объявлен таймаутом: {rows(p)[0]}'
    test('exec','E11 exit 124 не является таймаутом',timeout124)
    test('exec','E12 --lossless объявленный в плане',lambda:expect(ex('--lossless',*cmd('lossless','echo x')),0))
    test('exec','E13 --until на поддерживаемом read',lambda:expect(ex('--until','2020-01-01',*read('until',repo/'tracked.txt')),0))
    def unsupported_date():
        marker=tmp/'date-must-not-run'
        p=ex('--since','2020-01-01',*read('date-first',repo/'tracked.txt'),
             *cmd('date-unsupported',f'touch {q(marker)}'))
        expect(p,2)
        assert 'unsupported for command' in rows(p)[0]['error'] and not marker.exists()
    test('exec','E31 неподдерживаемая дата отклоняет весь batch',unsupported_date)
    def git_date_conflicts():
        for option in ('--since-as-filter=1970-01-01', '--max-age=0', '--min-age=0'):
            p=ex('--since','2100-01-01',*cmd('date-conflict',f'git log {option}'),cwd=repo)
            expect(p,2)
            assert 'cannot be safely applied' in rows(p)[0]['error']
    test('exec','E32 конфликтующие флаги даты git',git_date_conflicts)
    def status_nul_and_pathspec():
        for suffix in ('-z','-- tracked.txt'):
            expected=proc(['git','status',*shlex.split(suffix)],cwd=repo); expect(expected)
            p=ex(*cmd('status-fidelity',f'git status {suffix}'),cwd=repo,env=no_dedup); expect(p)
            row=rows(p)[0]
            assert row['cmd_executed']==f'git status {suffix}',row['cmd_executed']
            assert Path(row['stdout']['path']).read_bytes()==expected.stdout.encode()
            if suffix=='-z' and '\0' in expected.stdout:
                assert 'view' not in row and row['processing']['state']=='skipped_nul_stdout'
    test('exec','E33 git status -z и pathspec без подмены',status_nul_and_pathspec)
    def status_long_path():
        work=tmp/'status-long-repo'; work.mkdir()
        expect(proc(['git','init','-q',work]))
        parts=['d'*110,'e'*110,'f'*110,'important.txt']
        file=work.joinpath(*parts); file.parent.mkdir(parents=True); file.write_text('new')
        p=ex(*cmd('status-long','git status --untracked-files=all'),cwd=work,env=no_dedup); expect(p)
        r=rows(p)[0]; path='/'.join(parts)
        assert path in content(r,'stdout') and path in content(r,'view')
    test('exec','E34 git status сохраняет длинный путь',status_long_path)
    def status_explicit_format():
        for flag in ('-b','--branch','--long','-bs'):
            expected=proc(['git','status',flag],cwd=repo); expect(expected)
            p=ex(*cmd('status-format',f'git status {flag}'),cwd=repo,env=no_dedup); expect(p)
            r=rows(p)[0]
            assert r['cmd_executed']==f'git status {flag}' and not r['processing']['defaults_used']
            assert Path(r['stdout']['path']).read_bytes()==expected.stdout.encode()
    test('exec','E35 git status уважает заданный формат',status_explicit_format)
    def remote_long_url():
        work=tmp/'remote-long-repo'; work.mkdir()
        expect(proc(['git','init','-q',work]))
        url='https://example.invalid/'+'x'*310+'/repo.git'
        expect(proc(['git','remote','add','origin',url],cwd=work))
        cfg=tmp/'remote-long-config.json'; cfg.write_text(json.dumps({'plugins':{'git/remote':{'ratio_gate':2}}}))
        p=ex(*cmd('remote-long','git remote -v'),cwd=work,env={'MULTI_CLI_CONFIG':str(cfg)}); expect(p)
        r=rows(p)[0]; assert url in content(r,'stdout') and url in content(r,'view')
    test('exec','E36 git remote сохраняет длинный URL',remote_long_url)
    def log_implicit_path():
        p=ex(*cmd('log-implicit-path','git log --format=%s tracked.txt'),cwd=repo,env=no_dedup); expect(p)
        r=rows(p)[0]
        assert 'initial' in content(r,'stdout') and r['processing']['defaults_used']
        assert r['cmd_executed'].index('-n 10') < r['cmd_executed'].index('tracked.txt')
    test('exec','E37 git log с неявным pathspec сохраняет defaults',log_implicit_path)
    def add_empty_confirmation():
        work=tmp/'add-confirm-repo'; work.mkdir(); expect(proc(['git','init','-q',work]))
        (work/'tracked.txt').write_text('committed\n'); expect(proc(['git','add','tracked.txt'],cwd=work))
        expect(proc(['git','-c','user.name=A','-c','user.email=a@example.invalid',
                     'commit','-qm','initial'],cwd=work))
        bad=ex(*cmd('add-failure','git add -- no-such-file'),cwd=work,env=no_dedup); expect(bad,1)
        row=rows(bad)[0]
        assert row['status']=='error' and 'on_empty' not in row['processing']['applied']
        assert 'staged' not in content(row,'view') and 'git add completed' not in content(row,'view')
        # Adding an already committed file is a successful no-op.
        p=ex(*cmd('add-noop','git add tracked.txt'),cwd=work,env=no_dedup); expect(p)
        row=rows(p)[0]; assert 'git add completed (no stdout)' in content(row,'view')
        assert 'staged' not in content(row,'view')
        index=proc(['git','diff','--cached','--name-only'],cwd=work); expect(index); assert not index.stdout
    test('exec','E38 git add не сообщает успех при ошибке',add_empty_confirmation)
    def lockfile_mixed_diff():
        work=tmp/'lockfile-repo'; work.mkdir(); expect(proc(['git','init','-q',work]))
        (work/'Cargo.lock').write_text('version 1\n'); (work/'app.py').write_text('old value\n')
        expect(proc(['git','add','.'],cwd=work))
        expect(proc(['git','-c','user.name=A','-c','user.email=a@example.invalid',
                     'commit','-qm','initial'],cwd=work))
        (work/'Cargo.lock').write_text('version 2\n'); (work/'app.py').write_text('new value\n')
        p=ex(*cmd('lockfile-diff','git diff'),cwd=work,env=no_dedup); expect(p)
        r=rows(p)[0]; view=content(r,'view')
        assert '[lockfile changed: Cargo.lock' in view and '+new value' in view
        assert '+version 2' in content(r,'stdout')
    test('exec','E39 lockfile-сводка сохраняет соседний diff',lockfile_mixed_diff)
    def status_explicit_view():
        for args in (['--long'],['-b'],['--short'],['--porcelain=v2','--branch'],['--','tracked.txt']):
            native=proc(['git','status',*args],cwd=repo); expect(native)
            command='git status '+shlex.join(args)
            p=ex(*cmd('status-format-view',command),cwd=repo,env=no_dedup); expect(p)
            row=rows(p)[0]; selected=row.get('view') or row['stdout']
            assert Path(selected['path']).read_bytes()==native.stdout.encode()
    test('exec','E40 явные форматы git status сохраняют порядок',status_explicit_view)
    test('exec','E14 duplicate ID',lambda:expect(ex(*cmd('dup','echo a'),*cmd('dup','echo b')),2))
    test('exec','E15 --expand отсутствует',lambda:expect(ex('--expand','missing-id'),2))

    def log_short_option():
        for i in range(5):
            p=proc(['git','commit','--allow-empty','-qm',f'commit-{i}'],cwd=repo); assert p.returncode==0
        p=ex(*cmd('logshort','git log --oneline -1'),cwd=repo,env=no_dedup); expect(p)
        out=content(rows(p)[0],'stdout').splitlines()
        assert len(out)==1, f'ожидалась 1 запись, получено {len(out)}; cmd_executed={rows(p)[0]["cmd_executed"]!r}'
    test('exec','E16 git log -1 не переопределяется defaults',log_short_option)
    def diff_context():
        (repo/'context.txt').write_text(''.join(f'row{i}\n' for i in range(1,15)))
        for args in [('add','context.txt'),('commit','-qm','context')]:
            p=proc(['git',*args],cwd=repo); assert p.returncode==0
        (repo/'context.txt').write_text(''.join(('CHANGED\n' if i==8 else f'row{i}\n') for i in range(1,15)))
        p=ex(*cmd('diffctx','git diff -U4 -- context.txt'),cwd=repo,env=no_dedup); expect(p)
        out=content(rows(p)[0],'stdout')
        assert ' row4' in out and ' row12' in out, f'контекст потерян: cmd_executed={rows(p)[0]["cmd_executed"]!r}; stdout={out!r}'
    test('exec','E17 git diff -U4 не переопределяется defaults',diff_context)
    def diff_path():
        p=ex(*cmd('diffpath','git diff -U4 context.txt'),cwd=repo,env=no_dedup); expect(p)
        assert 'CHANGED' in content(rows(p)[0],'stdout')
    test('exec','E26 git diff с путём не ломается rewrite',diff_path)
    def read_partial_newline():
        f=tmp/'partial-nolf'; f.write_bytes(b'first\nlast')
        p=ex(*read('rpartial',f'{f} +1 1'),env=no_dedup); expect(p)
        assert content(rows(p)[0],'read')=='first\n',repr(content(rows(p)[0],'read'))
    test('exec','E27 --read сохраняет newline среза',read_partial_newline)
    def binary_metadata():
        f=tmp/'binary.dat'; f.write_bytes(b'abc\0xyz\xff')
        p=ex(*read('rbinary',f),env=no_dedup); expect(p)
        assert not content(rows(p)[0],'read'),f'бинарное содержимое выведено как текст: {content(rows(p)[0],"read")!r}'
    test('exec','E28 --read бинарного файла metadata-only',binary_metadata)
    def attr_since_explicit():
        p=ex('--attr','since=2100-01-01',*cmd('attrsince','git log --format=%s'),cwd=repo,env=no_dedup); expect(p)
        assert 'initial' not in content(rows(p)[0],'stdout'), f'attr since не ограничил вывод: {rows(p)[0].get("attrs")}'
    test('exec','E29 --attr since ограничивает git log',attr_since_explicit)
    def errors_empty():
        testfile=tmp/'emptytest.py'; testfile.write_text('x = 1\n')
        p=ex(*cmd('emptytest',f'pytest -q --no-cov {q(testfile)}'),env=no_dedup); expect(p,1)
        assert 'errors' in rows(p)[0], f'error-плагин не создал sidecar: {rows(p)[0]}'
    test('exec','E18 error-плагин создаёт sidecar без распознанных строк',errors_empty)
    def error_dedup_count():
        p=ex(*cmd('errdup',"printf 'ERROR: same\nERROR: same\n'"),env=no_dedup); expect(p)
        row=rows(p)[0]; assert row.get('errors'); side=Path(row['errors']['file']).read_text()
        assert '2' in side or '×2' in side, f'нет счётчика повторов: {side!r}'
    test('exec','E19 точные дубли ошибок сохраняют счётчик',error_dedup_count)
    def raw_bypass_exact():
        p=ex('--raw',*cmd('rawcheck',"printf 'a\\nb\\n'; printf warn >&2"),env=no_dedup); expect(p)
        assert content(rows(p)[0],'stdout')=='a\nb\n' and content(rows(p)[0],'stderr')=='warn'
    test('exec','E20 --raw сохраняет stdout и stderr',raw_bypass_exact)
    def missing_input(): return expect(ex('--input',tmp/'none.json'),2)
    test('exec','E21 --input отсутствующий файл',missing_input)
    test('exec','E22 --mode неверный',lambda:expect(ex('--mode','fast',*cmd('bmode','echo x')),2))
    test('exec','E23 --timeout неверное число',lambda:expect(ex('--timeout','abc',*cmd('bt','echo x')),2))
    test('exec','E24 --expand конфликт с --cmd',lambda:expect(ex('--expand','x',*cmd('e','echo x')),2))
    def lossless_conf():
        conf=tmp/'lossless.json'; conf.write_text(json.dumps({'lossless':True,'dedup':{'enabled':False}}))
        p=ex(*cmd('lc','printf \"abc\\n\"'),env={'MULTI_CLI_CONFIG':str(conf)}); expect(p)
        assert content(rows(p)[0],'stdout')=='abc\n'
    test('exec','E25 lossless конфигурация raw stdout',lossless_conf)

    def no_pyyaml():
        p=proc([PY,'-S','-m','multi_cli.exec',*cmd('noyaml','git status')],cwd=repo,env=no_dedup)
        expect(p); actual=rows(p)[0]['processing']['plugin']
        assert actual=='git/status', f'при запуске без site-packages выбран {actual}, плагины и hints пропали'
    test('packaging','P01 работа встроенных манифестов без PyYAML',no_pyyaml)
    def bench_entry():
        p=proc([str(Path(PY).parent/'multi-bench'),'--help'])
        expect(p)
    if (Path(PY).parent/'multi-bench').exists(): test('packaging','P02 установленный multi-bench',bench_entry)
    else: report('packaging','P02 установленный multi-bench','FAIL','entry point отсутствует в pyproject.toml и .venv/bin')

    # Fallback: отдельный PATH без rg, но с настоящим /usr/bin/grep.
    fallback=tmp/'fallback-bin'; fallback.mkdir()
    grep_path=shutil.which('grep'); assert grep_path
    (fallback/'grep').symlink_to(grep_path)
    fe={'PATH':str(fallback)}
    def sr(*args, fallback=False):
        return search('--root',tree,'--flat','--rank','none','--max-per-file','100',*args,env=fe if fallback else None)
    def lines(p): return sorted((Path(r['file']).relative_to(tree).as_posix(),r['line'],r['match']) for r in rows(p))
    def both(*args):
        a=sr(*args); b=sr(*args,fallback=True); expect(a); expect(b)
        aa=lines(a); bb=lines(b); assert aa==bb,f'rg={aa!r}; grep={bb!r}'
    def hidden_defaults():
        hidden_root=tmp/'.explicit-root'; hidden_root.mkdir()
        (hidden_root/'shown.txt').write_text('needle\n')
        (hidden_root/'.secret.txt').write_text('needle\n')
        (hidden_root/'.nested').mkdir(); (hidden_root/'.nested'/'hit.txt').write_text('needle\n')
        for flags in (('--flat',), ('--count',)):
            for env in ({}, fe):
                p=search('--root',str(hidden_root),*flags,'needle',env=env); expect(p)
                assert [Path(r['file']).name for r in rows(p)] == ['shown.txt']
    test('fallback','S26 скрытые файлы и явный скрытый root',hidden_defaults)
    def excluded_explicit_root():
        root=tmp/'vendor'/'nested'; root.mkdir(parents=True)
        (root/'hit.txt').write_text('needle\n')
        for flags in (('--flat',), ('--count',), ('--flat','--include','*.txt')):
            for env in ({}, fe):
                p=search('--root',str(root),*flags,'needle',env=env); expect(p,1)
                assert not rows(p), f'исключённый root вернул записи: {rows(p)}'
    test('fallback','S27 явно заданный root внутри vendor',excluded_explicit_root)
    def include_exclude():
        root=tmp/'include-exclude'; root.mkdir()
        (root/'keep.txt').write_text('needle\n'); (root/'secret.txt').write_text('needle\n')
        (root/'zero.txt').write_text('other\n')
        for flags in (('--flat',), ('--flat','--only-matching'), ('--count',)):
            for env in ({}, fe):
                p=search('--root',str(root),'--include','*.txt','--exclude','secret.txt',
                         *flags,'needle',env=env); expect(p)
                names={Path(r['file']).name for r in rows(p)}
                assert 'secret.txt' not in names and 'keep.txt' in names, names
                if '--count' in flags: assert names=={'keep.txt','zero.txt'},names
    test('fallback','S28 exclude имеет приоритет над include',include_exclude)
    def directory_wildcard_exclude():
        root=tmp/'exclude-wildcard'; root.mkdir(); nested=root/'dir.tmp'; nested.mkdir()
        (root/'keep.txt').write_text('needle\n'); (nested/'hit.txt').write_text('needle\n')
        for env in ({}, fe):
            for flags in (('--flat',), ('--count',)):
                p=search('--root',root,'--include','*.txt','--exclude','*.tmp',*flags,'needle',env=env)
                expect(p); assert {Path(r['file']).name for r in rows(p)}=={'keep.txt'}
                p=search('--root',nested,'--include','*.txt','--exclude','*.tmp',*flags,'needle',env=env)
                expect(p); assert {Path(r['file']).name for r in rows(p)}=={'hit.txt'}
    test('fallback','S29 glob исключает каталог, но не явный root',directory_wildcard_exclude)
    def positional_exact():
        root=tmp/'positional-exact'; root.mkdir(); (root/'sub').mkdir()
        target=root/'file[1].txt'; target.write_text('needle\n')
        (root/'sub'/'file[1].txt').write_text('needle\n')
        for env in ({}, fe):
            for flags in (('--flat',), ('--flat','-o'), ('--count',)):
                p=search(*flags,'-e','needle',str(target),env=env); expect(p)
                assert len(rows(p))==1 and rows(p)[0]['file']==str(target),rows(p)
    test('fallback','S30 позиционный файл не glob и не поддерево',positional_exact)
    def recursive_explicit_missing():
        cwd=tmp/'recursive-missing'; cwd.mkdir(); (cwd/'outside.txt').write_text('needle\n')
        missing=cwd/'absent.txt'
        for env in ({}, fe):
            p=search('-r','-e','needle','--flat',str(missing),cwd=cwd,env=env)
            expect(p,2); assert rows(p) and 'error' in rows(p)[0]
    test('fallback','S31 -r -e не превращает отсутствующий путь в шаблон',recursive_explicit_missing)
    def mixed_caseless_patterns():
        root=tmp/'caseless-patterns'; root.mkdir(); (root/'hit.txt').write_text('NEEDLE\n123\n')
        for flags in (('--flat',), ('--flat','-o'), ('--count',)):
            args=['--root',str(root),'--rank','none',*flags,'-e','needle','-e','[0-9]+']
            a=search(*args); b=search(*args,env=fe); expect(a); expect(b)
            assert rows(a)==rows(b),f'rg={rows(a)} fallback={rows(b)}'
            if '--count' in flags: assert rows(a)[0]['count']==2
            else: assert any(row['line']==1 and row['match']=='NEEDLE' for row in rows(a))
    test('fallback','S32 smart-case со вторым бескастовым шаблоном',mixed_caseless_patterns)
    def include_hidden_dirs():
        root=tmp/'include-hidden'; root.mkdir()
        for name in ['visible.txt','.blocked/hit.txt','.allowed.txt/hit.txt']:
            path=root/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('needle\n')
        for flags in (('--flat',), ('--count',)):
            for env in ({},fe):
                p=search('--root',root,'--include','*.txt',*flags,'needle',env=env); expect(p)
                found={str(Path(r['file']).relative_to(root)) for r in rows(p)}
                assert found=={'visible.txt','.allowed.txt/hit.txt'},found
    test('fallback','S33 basename include не открывает все скрытые каталоги',include_hidden_dirs)
    test('fallback','S01 простой поиск и двоеточия в тексте',lambda:both('alpha'))
    test('fallback','S02 fixed strings',lambda:both('-F','alpha'))
    test('fallback','S03 ignore-case',lambda:both('-i','ALPHA'))
    test('fallback','S04 invert',lambda:both('-v','alpha'))
    def fallback_context():
        p=sr('--context','1','alpha',fallback=True); expect(p)
        assert any('ctx_before' in r or 'ctx_after' in r for r in rows(p)), 'fallback не вернул контекст'
    test('fallback','S05 context 1',fallback_context)
    def mixed_case():
        f=tree/'mixed.txt'; f.write_text('ALPHA\nbeta\n')
        try:
            a=search('--flat','-e','alpha','-e','NOMATCH',f)
            b=search('--flat','-e','alpha','-e','NOMATCH',f,env=fe)
            assert a.returncode==b.returncode and rows(a)==rows(b), f'rg={a.stdout!r} grep={b.stdout!r}'
        finally: f.unlink()
    test('fallback','S06 smart-case для нескольких паттернов',mixed_case)
    def fallback_exclude(): both('--exclude','*.txt','alpha')
    # Оба бэкенда должны вернуть пустой результат, а не успех.
    test('fallback','S07 exclude все файлы',lambda:[expect(sr('--exclude','*.txt','alpha'),1),expect(sr('--exclude','*.txt','alpha',fallback=True),1)] and 'rc=1 в обоих')
    def missing_file():
        p=search('--flat','alpha',tmp/'missing.txt'); expect(p,2)
    test('search','S08 позиционный отсутствующий файл',missing_file)
    def output_errors():
        p=search('--root',tree,'--flat','--output',tmp/'parent-file'/'x','alpha')
        expect(p,2)
    (tmp/'parent-file').write_text('not a directory')
    test('search','S09 недоступный --output без traceback',output_errors)
    def neg_limit():
        p=sr('--max-per-file','-1','alpha'); expect(p,2)
    test('search','S10 отрицательный max-per-file',neg_limit)
    def zero_limit():
        for fallback in (False, True):
            p=sr('--max-total','0','alpha',fallback=fallback); expect(p)
            assert rows(p)==[]
            meta=objects(p)[-1]['_meta']
            full=Path(meta['matches_file']['path']).read_text().splitlines()
            assert meta['shown']==0 and meta['total']>0 and meta['skipped']==meta['total']==len(full)
        return 'rc=0; inline пуст, полные совпадения сохранены обоими backend'
    test('search','S11 нулевой max-total',zero_limit)
    def fallback_dir_exclusions():
        (tree/'vendor').mkdir(); (tree/'vendor'/'third.txt').write_text('specialneedle\n')
        a=sr('specialneedle'); b=sr('specialneedle',fallback=True)
        expect(a,1); expect(b,1)
    test('fallback','S12 исключения vendor совпадают',fallback_dir_exclusions)
    def syntax_unicode():
        f=tree/'unicode.txt'; f.write_text('éclair 123\n')
        try:
            p=sr('-o',r'\p{L}+',fallback=False); expect(p)
            hit=next(r for r in rows(p) if r['file']==str(f))
            assert hit['match']=='éclair',repr(hit)
        finally: f.unlink()
    test('search','S13 -o и Rust Unicode regex',syntax_unicode)
    def paired_context():
        f=tree/'adjacent.txt'; f.write_text('alpha one\nalpha two\n')
        try:
            p=sr('-C1','alpha'); expect(p)
            rr=[r for r in rows(p) if r['file']==str(f)]
            assert len(rr)==2 and 'ctx_after' in rr[0] and 'ctx_before' in rr[1],repr(rr)
        finally: f.unlink()
    test('search','S14 контекст при соседних совпадениях',paired_context)

    def e_path():
        p=search('--flat','-e','alpha',tree/'a.txt'); expect(p,0,lambda p: all(r['file']==str(tree/'a.txt') for r in rows(p)))
    test('search','S15 -e и позиционный файл',e_path)
    def count_zero():
        p=search('--count','--root',tree,'notfound-123'); expect(p,1)
        assert any(r.get('count')==0 for r in rows(p)), f'grep -c печатает нули; rows={rows(p)!r}'
    test('search','S16 -c выдаёт нули для файлов без совпадений',count_zero)
    def invert_only():
        f=tmp/'inv.txt'; f.write_text('yes\nno\n')
        p=search('--flat','--rank','none','-v','-o','yes',f)
        baseline=proc(['grep','-v','-o','yes',f])
        assert baseline.returncode == 0 and baseline.stdout == ''
        expect(p,0)
        assert not rows(p),f'grep -v -o не выводит совпадений; multi-search={rows(p)!r}'
    test('search','S17 комбинация -v -o',invert_only)
    def max_count_file():
        f=tmp/'countall'; f.write_text('x\n'*20)
        p=search('--count','--max-per-file','100','x',f); expect(p,0)
        assert rows(p)[0]['count']==20
    test('search','S18 -c с расширенным лимитом',max_count_file)
    def bool_equals():
        p=search('--root',tree,'--flat','--ignore-case=false','OMEGA')
        expect(p,2)
    test('search','S19 булев --flag=value отклоняется',bool_equals)
    def pos_file_e():
        p=search('--flat','--regexp=alpha',tree/'a.txt'); expect(p,0)
    test('search','S20 --regexp= и позиционный файл',pos_file_e)
    def after_fallback():
        p=sr('-A1','alpha',fallback=True); expect(p)
        assert any('ctx_after' in r for r in rows(p))
    test('fallback','S21 -A1 в fallback',after_fallback)
    def custom_spill_exclusion():
        spill=tree/'custom-results'
        p=ex(*cmd('customspill','printf SPILLUNIQUETOKEN'),env={'MULTI_CLI_RESULTS':str(spill)},cwd=tmp); expect(p)
        p=search('--root',tree,'--flat','SPILLUNIQUETOKEN',env={'MULTI_CLI_RESULTS':str(spill)})
        expect(p,1)
    test('search','S25 исключение пользовательского каталога spill',custom_spill_exclusion)
    def recursive_long():
        p=search('--recursive','--flat','alpha',tree/'sub'); expect(p,0,lambda p: all('/sub/' in r['file'] for r in rows(p)))
    test('search','S22 --recursive с каталогом',recursive_long)
    def multi_includes():
        p=search('--root',tree,'--flat','--include','a.txt','--include','b.txt','alpha'); expect(p,0)
        assert {Path(r['file']).name for r in rows(p)}=={'a.txt','b.txt'}
    test('search','S23 повторяемый --include',multi_includes)
    def count_files_flags():
        p=sr('-cl','alpha'); expect(p,0)
        assert all(set(r)=={'file'} for r in rows(p)),f'ожидалось поведение grep -l; {rows(p)!r}'
    test('search','S24 комбинация -c -l',count_files_flags)

    def hook_side_effect():
        marker=tmp/'hook-marker'; command=f'git status ; printf x >> {q(marker)}'
        payload={'tool_input':{'command':command}, 'tool_response':{'stdout':'original-hook-output','stderr':'','exitCode':0}}
        p=call('multi_cli.hooks','post',cwd=repo,env={'MULTI_CLI_HOOKS':'1'},input=json.dumps(payload))
        expect(p); assert not marker.exists(),f'post повторно выполнил shell-команду: {marker.read_text()!r}'
        summary=json.loads(p.stdout); assert summary['status']=='ok' and summary['exit']==0
        saved=tmp/'spill'/__import__('datetime').date.today().isoformat()/(summary['id']+'.stdout')
        assert saved.read_text()=='original-hook-output', 'post не сохранил полученный вывод'
    test('hooks','H01 post не исполняет команду повторно',hook_side_effect)
    def hook_input_shape():
        p=call('multi_cli.hooks','pre',env={'MULTI_CLI_HOOKS':'1'},input='[]'); expect(p)
    test('hooks','H02 pre fail-open на не-object JSON',hook_input_shape)
    def bench_missing_baseline():
        tasks=tmp/'tasks.json'; tasks.write_text('[{"id":"bench","cmd":"printf abc","must_preserve":["abc"]}]')
        p=call('multi_cli.bench',tasks,'--baseline',tmp/'nonexistent.json'); expect(p,2)
    test('bench','H03 отсутствующий baseline не игнорируется',bench_missing_baseline)
    def bench_unusable_task():
        tasks=tmp/'bad-tasks.json'; tasks.write_text('[42]')
        p=call('multi_cli.bench',tasks); expect(p,2)
    test('bench','H04 некорректный объект задачи',bench_unusable_task)
    def bench_whitespace_facts():
        marker=tmp/'bench-must-not-run'
        tasks=tmp/'blank-fact-tasks.json'; tasks.write_text(json.dumps([
            {'cmd':f'touch {q(marker)}'}, {'cmd':'printf fact','must_preserve':[' \t']}]))
        for mode in ([],['--ab']):
            p=call('multi_cli.bench',tasks,*mode); expect(p,2)
            assert 'must_preserve' in objects(p)[0]['error'] and not marker.exists()
    test('bench','H07 пробельный факт отклоняется до запуска пакета',bench_whitespace_facts)
    def recall_cli_sidecar():
        stdout=tmp/'recall.stdout'; stdout.write_text('ERROR: short\nERROR: longer\n')
        view=tmp/'recall.view'; view.write_text('')
        sidecar=tmp/'recall.errors'; sidecar.write_text('ERROR: longer\n')
        p=call('tests.fact_recall',stdout,view); expect(p,1); assert 'LOST: ERROR: short' in p.stdout
        sidecar.write_text('ERROR: short\nERROR: longer\n')
        p=call('tests.fact_recall',stdout,view); expect(p); assert 'ok:' in p.stdout
    test('bench','H08 fact-recall читает sidecar и проверяет целые строки',recall_cli_sidecar)

    # Каждый манифест — реальная программа или явное ограничение/пропуск.
    pkg=tmp/'package'; pkg.mkdir(); (pkg/'package.json').write_text(json.dumps({'name':'audit-fixture','version':'1.0.0','scripts':{'hello':'echo npm-marker'}}))
    (tmp/'pass_test.py').write_text('def test_ok():\n    assert True\n')
    (tmp/'clean.py').write_text('value: int = 1\n')
    (tmp/'clean.js').write_text('const answer = 1;\nconsole.log(answer);\n')
    (tmp/'clean.ts').write_text('const answer: number = 1;\nconsole.log(answer);\n')
    (tmp/'clean.test.js').write_text('test("works", () => { expect(1).toBe(1); });\n')
    node_modules=ROOT/'.venv-rivals/cli-tools/node_modules'
    if node_modules.is_dir(): (tmp/'node_modules').symlink_to(node_modules, target_is_directory=True)
    bare=tmp/'remote.git'; p=proc(['git','init','--bare','-q',bare]); assert p.returncode==0,p.stderr
    wheel=tmp/'auditfixture-1.0-py3-none-any.whl'
    with zipfile.ZipFile(wheel, 'w') as z:
        z.writestr('auditfixture.py', 'answer = 42\n')
        z.writestr('auditfixture-1.0.dist-info/METADATA', 'Metadata-Version: 2.1\nName: auditfixture\nVersion: 1.0\n')
        z.writestr('auditfixture-1.0.dist-info/WHEEL', 'Wheel-Version: 1.0\nGenerator: audit\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
        z.writestr('auditfixture-1.0.dist-info/RECORD', 'auditfixture.py,,\nauditfixture-1.0.dist-info/METADATA,,\nauditfixture-1.0.dist-info/WHEEL,,\nauditfixture-1.0.dist-info/RECORD,,\n')
    rust=tmp/'rustproj'; rust.mkdir(); (rust/'src').mkdir()
    (rust/'Cargo.toml').write_text('[package]\nname = "audit_rust"\nversion = "0.1.0"\nedition = "2021"\n')
    (rust/'src'/'lib.rs').write_text('#[test]\nfn check() { assert_eq!(1,1); }\n')
    goproj=tmp/'goproj'; goproj.mkdir()
    (goproj/'go.mod').write_text('module example.invalid/audit\n\ngo 1.20\n')
    (goproj/'audit_test.go').write_text('package audit\nimport "testing"\nfunc TestOk(t *testing.T) {}\n')
    # All write operations are restricted to the disposable repository/package.
    plugin_cases={
      'git/status':('git status',repo), 'git/log':('git log --oneline -3',repo),
      'git/diff':('git diff',repo), 'git/show':('git show --stat HEAD',repo),
      'git/branch':('git branch --list',repo), 'git/remote':('git remote -v',repo),
      'git/stash':('git stash list',repo), 'git/blame':('git blame -L 1,2 -- tracked.txt',repo),
      'git/add':('git add tracked.txt',repo), 'git/commit':('git commit -m audit-change',repo),
      'git/push':(f'git push {q(bare)} HEAD:refs/heads/audit',repo),
      'search/ls':(f'ls -la {q(tree)}',tmp), 'search/find':(f'find {q(tree)} -type f',tmp),
      'search/grep':(f'grep -rn alpha {q(tree)}',tmp), 'search/rg':(f'rg -n alpha {q(tree)}',tmp),
      'search/tree':(f'tree {q(tree)}',tmp), 'read/cat':(f'cat {q(long)}',tmp),
      'read/head':(f'head -n 20 {q(long)}',tmp), 'read/tail':(f'tail -n 20 {q(long)}',tmp),
      'read/nl':(f'nl {q(long)}',tmp), 'read/sed':(f"sed -n '41,80p' {q(long)}",tmp),
      'test/pytest':(f'pytest -q --no-cov {q(tmp/"pass_test.py")}',tmp),
      'test/pytest-module':(f'python3 -m pytest -q --no-cov {q(tmp/"pass_test.py")}',tmp),
      'build/npm-install':('npm install --ignore-scripts --offline',pkg),
      'build/npm-i':('npm i --ignore-scripts --offline',pkg),
      'build/npm-run':('npm run hello',pkg), 'pkg/npm-ls':('npm ls --depth=0',pkg),
      'build/curl':(f'curl {q((tmp/"many.txt").as_uri())}',tmp),
      'build/cargo':('cargo --version',rust),
      'build/cargo-build':('cargo build --offline',rust),
      'test/cargo-test':('cargo test --offline',rust),
      'lint/clippy':('cargo clippy --offline',rust),
      'test/go-test':('go test ./...',goproj),
      'pkg/pip-install':(f'pip install --no-index --no-deps --target {q(tmp/"pip-target")} {q(wheel)}',tmp), 'pkg/pip3-install':(f'pip3 install --no-index --no-deps --target {q(tmp/"pip3-target")} {q(wheel)}',tmp),
      'gh/api':('gh api --help',tmp), 'gh/pr':('gh pr --help',tmp), 'gh/run':('gh run list --help',tmp),
      'gh/run-view':('gh run view --help',tmp),
      'lint/ruff':(f'ruff check {q(tmp/"clean.py")}',tmp),
      'lint/mypy':(f'mypy --cache-dir {q(tmp/"mypy-cache")} {q(tmp/"clean.py")}',tmp),
      'lint/eslint':(f'eslint --no-config-lookup {q(tmp/"clean.js")}',tmp),
      'lint/prettier':(f'prettier --check {q(tmp/"clean.js")}',tmp),
      'lint/tsc':(f'tsc --noEmit --skipLibCheck {q(tmp/"clean.ts")}',tmp),
      'test/jest':(f'jest --runInBand --config="{{}}" --runTestsByPath {q(tmp/"clean.test.js")}',tmp),
      'test/jest-npx':(f'npx jest --runInBand --config="{{}}" --runTestsByPath {q(tmp/"clean.test.js")}',tmp),
    }
    def bench_view_fact():
        fixture=tmp/'bench-large.txt'
        fixture.write_text(''.join(('FACT_SHOULD_SURVIVE\n' if i==150 else f'line-{i}\n') for i in range(300)))
        c=f'cat {q(fixture)}'
        t=tmp/'bench-view.json'; t.write_text(json.dumps([{'id':'bview','cmd':c,'must_preserve':['FACT_SHOULD_SURVIVE']}]))
        previous=set((tmp/'spill').rglob('bench-*.view'))
        p=call('multi_cli.bench',t,env=no_dedup); expect(p,1)
        created=set((tmp/'spill').rglob('bench-*.view')) - previous
        assert len(created)==1, f'ожидается один новый view, получено {len(created)}'
        b=json.loads(p.stdout); view=created.pop().read_text()
        assert 'FACT_SHOULD_SURVIVE' not in view, 'fixture должна исключать факт из view'
        assert b['passed']==0 and b['results'][0]['missing']==['FACT_SHOULD_SURVIVE'], f'bench засчитал факт только из raw: {b}'
    test('bench','H05 must_preserve учитывает агентский view',bench_view_fact)
    def bench_empty():
        t=tmp/'emptytasks.json'; t.write_text('[]')
        expect(call('multi_cli.bench',t),2)
    test('bench','H06 пустой benchmark не успешен',bench_empty)

    # Manifest names and match prefixes are the catalogue source.
    sys.path.insert(0,str(ROOT))
    from multi_cli.plugins import _pyplugin
    _pyplugin.reset_plugins()
    _pyplugin._ensure_loaded()
    manifests=[{'name': getattr(cls, 'name', ''),
                'match': {'argv_prefix': list(getattr(cls, 'argv_prefix', ()) or ())},
                'tests': getattr(cls, 'tests', ()) or ()}
               for cls in _pyplugin.PLUGINS.values()]
    byname={m['name']:m for m in manifests}
    for name in sorted(byname):
        if name=='git/_parent':
            report('plugins',name,'N/A','родительский манифест без собственной команды')
            continue
        if name not in plugin_cases:
            prefix=byname[name].get('match',{}).get('argv_prefix',[])
            binary=str(prefix[0]) if prefix else ''
            reason = 'отсутствует исполняемый файл '+binary if not shutil.which(binary,path=ENV['PATH']) else 'не запускалось: требует специальной локальной фикстуры, сервиса или сетевого доступа'
            report('plugins',name,'SKIP',reason)
            continue
        command,cwd=plugin_cases[name]; binary=shlex.split(command)[0]
        missing = missing_plugin_tool(name, binary, ENV['PATH'])
        if missing:
            report('plugins',name,'SKIP','отсутствует локальный исполняемый файл '+missing); continue
        def plugin_case(name=name,command=command,cwd=cwd):
            p=ex(*cmd('plugin_'+name.replace('/','_'),command),cwd=cwd,env=no_dedup)
            expect(p); r=rows(p)[0]; actual=r.get('processing',{}).get('plugin')
            assert actual==name, f'ожидался {name}, выбран {actual}; cmd_executed={r.get("cmd_executed")!r}'
            if name in ('pkg/pip-install','pkg/pip3-install'):
                target = tmp/('pip-target' if name=='pkg/pip-install' else 'pip3-target')
                assert (target/'auditfixture.py').is_file(), f'нет установленного файла в {target}'
            if name=='build/npm-run': assert 'npm-marker' in content(r,'stdout')
            return f'rc=0; plugin={actual}; view={bool(r.get("view"))}; cmd={command}' + ('; только help, не API/установка' if command.endswith('--help') else '')
        test('plugins',name,plugin_case)
        if command.endswith('--help') and items[-1][2] == 'PASS':
            group,label,_,detail=items[-1]; items[-1]=(group,label,'PARTIAL',detail)

    def cargo_failing_test():
        (rust/'src'/'lib.rs').write_text('#[test]\nfn fail() { assert_eq!(1, 2); }\n')
        p=ex(*cmd('cargo_fail','cargo test --offline'),cwd=rust,env=no_dedup); expect(p,1)
        r=rows(p)[0]; assert r['status']=='error' and r.get('errors'), f'нет sidecar: {r}'
        return f'ошибка cargo подтверждена, sidecar={bool(r.get("errors"))}'
    if shutil.which('cargo',path=ENV['PATH']): test('error-plugins','cargo-test',cargo_failing_test)
    else: report('error-plugins','cargo-test','SKIP','cargo отсутствует')
    def go_failing_test():
        (goproj/'audit_test.go').write_text('package audit\nimport "testing"\nfunc TestFail(t *testing.T) { t.Fatal("bad") }\n')
        p=ex(*cmd('go_fail','go test ./...'),cwd=goproj,env=no_dedup); expect(p,1)
        r=rows(p)[0]; assert r['status']=='error' and r.get('errors'), f'нет sidecar: {r}'
        return f'ошибка go подтверждена, sidecar={bool(r.get("errors"))}'
    if shutil.which('go',path=ENV['PATH']): test('error-plugins','go-test',go_failing_test)
    else: report('error-plugins','go-test','SKIP','go отсутствует')

    # Ошибки в доступных тестовых/линтерных инструментах: не только happy path.
    (tmp/'bad.py').write_text('import module_that_does_not_exist_xyz\n')
    (tmp/'bad.ts').write_text('const broken: number = "not-a-number";\n')
    (tmp/'bad.js').write_text('doesNotExist();\n')
    (tmp/'bad.test.js').write_text('test("fails", () => { expect(1).toBe(2); });\n')
    (tmp/'fail_test.py').write_text('def test_fail():\n    assert 1 == 2\n')
    failcases={
        'ruff':f'ruff check {q(tmp/"bad.py")}',
        'mypy':f'mypy --cache-dir {q(tmp/"mypy-cache")} {q(tmp/"bad.py")}',
        'tsc':f'tsc --noEmit --skipLibCheck {q(tmp/"bad.ts")}',
        'eslint':f"eslint --no-config-lookup --rule 'no-undef: error' {q(tmp/'bad.js')}",
        'pytest':f'pytest -q --no-cov {q(tmp/"fail_test.py")}',
        'jest':f'jest --runInBand --config="{{}}" --runTestsByPath {q(tmp/"bad.test.js")}',
    }
    for name,command in failcases.items():
        tool=shlex.split(command)[0]
        if not shutil.which(tool,path=ENV['PATH']):
            report('error-plugins',name,'SKIP','отсутствует исполняемый файл '+tool); continue
        def failure_case(name=name,command=command):
            p=ex(*cmd('failed_'+name,command),env=no_dedup); expect(p,1)
            r=rows(p)[0]
            assert r['status']=='error', f'неверный статус: {r}'
            side=r.get('errors')
            assert side and Path(side['file']).is_file(),f'нет обязательного sidecar для {name}; plugin={r.get("processing")}; stdout={content(r,"stdout")[:400]!r}; stderr={content(r,"stderr")[:200]!r}'
            return f'rc=1, exit={r["exit"]}, sidecar создан; plugin={r["processing"]["plugin"]}'
        test('error-plugins',name,failure_case)

    stats={status:sum(i[2]==status for i in items) for status in ('PASS','FAIL','PARTIAL','SKIP','N/A')}
    linesout=['# 10. Расширенный аудит реальных вызовов','',
      'Команда: `.venv/bin/python scripts/audit_commands.py`. Временный репозиторий и пакет изолированы; сетевые операции не выполняются.',
      'В каждом пункте запущен реальный процесс. PASS у манифеста означает только успех выбранной команды и выбор плагина, не качество view и не все флаги.',
      'Fallback запускается с PATH без rg и настоящим grep. Набор не является исчерпывающим по всем комбинациям, ОС и версиям.', '',
      '| Раздел | Проверка / манифест | Статус | Детали |','|---|---|---|---|']
    for group,label,status,detail in items:
        esc=lambda x:str(x).replace('|','\\|').replace('\n',' ')[:1100]
        linesout.append(f'| {esc(group)} | {esc(label)} | {status} | {esc(detail)} |')
    linesout += ['',f"Итого: {len(items)}; PASS {stats['PASS']}, FAIL {stats['FAIL']}, PARTIAL {stats['PARTIAL']}, SKIP {stats['SKIP']}, N/A {stats['N/A']}.",
                 '', 'PARTIAL — запущена только справка, а не основная функциональность. FAIL — фактические расхождения с проверяемым ожиданием; см. отдельные баг-репорты. SKIP — не проверено.', '']
    (ROOT/'benchmark/audits/10-command-audit.md').write_text('\n'.join(linesout),encoding='utf8')
    print(stats)
    for group,label,status,detail in items:
        if status=='FAIL':print(group,label,detail)
    sys.exit(1 if stats['FAIL'] else 0)

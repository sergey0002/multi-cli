#!/usr/bin/env python3
"""Последовательный subprocess smoke справочника; временные данные не затрагивают проект."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
results = []

def run(mod, args=(), cwd=ROOT, stdin=None, env=None):
    return subprocess.run([PYTHON, '-m', mod, *map(str, args)], cwd=cwd,
                          env={**os.environ, **ENV, **(env or {})}, input=stdin,
                          text=True, capture_output=True, timeout=45)

def parse(p):
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]

def rows(p):
    return [x for x in parse(p) if '_meta' not in x]

def meta(p):
    return next(x['_meta'] for x in parse(p) if '_meta' in x)

def check(n, title, action):
    try:
        detail = action()
        results.append((n, title, 'PASS', detail or ''))
    except Exception as e:
        results.append((n, title, 'FAIL', f'{type(e).__name__}: {e}'))

def skip(n, title, why):
    results.append((n, title, 'SKIP', why))

def expect(p, rc=0, predicate=None):
    assert p.returncode == rc, f'rc={p.returncode}, ожидалось {rc}; stdout={p.stdout[:350]!r}; stderr={p.stderr[:200]!r}'
    if predicate is not None:
        assert predicate(p), f'не выполнено условие; stdout={p.stdout[:500]!r}; stderr={p.stderr[:200]!r}'
    return f'rc={p.returncode}'

def ex(*args, **kwargs): return run('multi_cli.exec', args, **kwargs)
def se(*args, **kwargs): return run('multi_cli.search', args, **kwargs)
def cmd(s, id='run'): return ['--cmd', f'id={id} :: {s}']
def path(row, field): return Path(row[field]['path'])
def ss(*a, root=True, flat=True, **kw):
    return se(*(['--root', str(T)] if root else []), *(['--flat'] if flat else []), *a, **kw)

with tempfile.TemporaryDirectory(prefix='multi-cli-smoke-') as tmp:
    tmp = Path(tmp); T = tmp/'tree'; T.mkdir(); (T/'sub').mkdir()
    (T/'a.txt').write_text('before\nalpha\na.pha\nwhole line here\nomega\nALPHA\nafter\n', encoding='utf8')
    (T/'sub'/'b.txt').write_text('alpha sub\n', encoding='utf8')
    (T/'other.bin').write_text('alpha binaryname\n', encoding='utf8')
    (tmp/'clean.py').write_text('value: int = 1\n')
    long = tmp/'long.txt'; long.write_text(''.join(f'line {i}\n' for i in range(1,301)))
    inp = tmp/'input.txt'; inp.write_text(json.dumps([{'id':'in1','cmd':'echo input-one'}, {'id':'in2','cmd':'echo input-two'}]))
    ENV = {'MULTI_CLI_RESULTS': str(tmp/'results'), 'MULTI_CLI_CONFIG': str(tmp/'missing-config'),
           'MULTI_CLI_ROW': 'full',
           'PYTHONPATH': str(ROOT), 'PATH': str(Path(PYTHON).parent)+os.pathsep+os.environ.get('PATH','')}
    q = shlex.quote
    def C(n, title, a): check(n,title,a)
    C('A1','help',lambda: expect(ex('--help'),predicate=lambda p:'Usage' in p.stdout))
    C('A2','cmd',lambda: expect(ex(*cmd('echo refneedle-ok','a2')),predicate=lambda p:path(rows(p)[0],'stdout').read_text().strip()=='refneedle-ok'))
    C('A3','batch',lambda: expect(ex(*cmd('echo one','a31'),*cmd('echo two','a32')),predicate=lambda p:len(rows(p))==2))
    C('A4','raw',lambda: expect(ex(*cmd('echo raw'),'--raw'),predicate=lambda p:meta(p).get('raw_bypass') is True))
    C('A5','detail meta/preview/full',lambda: [expect(ex(*cmd('echo detail'), '--detail', x),predicate=lambda p:len(rows(p))==1) for x in ('meta','preview','full')] and '3 режима')
    C('A6','detail bad',lambda: expect(ex(*cmd('echo a'),'--detail','mega'),2))
    C('A7','timeout',lambda: expect(ex(*cmd('sleep 5'),'--timeout','1'),1,lambda p:rows(p)[0]['timeout']))
    C('A8','input',lambda: expect(ex('--input',inp),predicate=lambda p:len(rows(p))==2))
    C('A9','mode sequential',lambda: expect(ex('--mode','sequential',*cmd('echo sequential'))))
    C('A10','gain',lambda: expect(ex('--gain',*cmd('echo gain')),predicate=lambda p:'gain' in meta(p)))
    C('A11','expand',lambda: expect(ex('--expand','a32'),predicate=lambda p:'two' in p.stdout))
    C('A12','filter',lambda: expect(ex('--filter','|hello|bye',*cmd('printf "hello\\nbye\\n"')),predicate=lambda p:'filter' in rows(p)[0]))
    C('A13','since',lambda: expect(ex('--since','2020-01-01',*cmd('echo since'))))
    C('A14','attr',lambda: expect(ex('--attr','tier=hot',*cmd('echo attr'))))
    C('A15','symbols',lambda: expect(ex('--symbols',ROOT/'multi_cli/exec.py'),predicate=lambda p:bool(parse(p))))
    C('A16','symbols conflict',lambda: expect(ex('--symbols','x',*cmd('echo x')),2))
    C('A17','symbols missing',lambda: expect(ex('--symbols',tmp/'no.py'),2))
    C('A18','no args',lambda: expect(ex(),2))
    C('A19','unknown flag',lambda: expect(ex('--bogus'),2,lambda p:'unknown flag' in p.stdout))
    C('A20','empty command',lambda: expect(ex('--cmd','id=a20 :: '),0,lambda p:rows(p)[0]['cmd']=='' and rows(p)[0]['status']=='ok'))
    def read(spec,id='read'): return ex('--read',f'id={id} :: {spec}')
    C('B1','read default',lambda: expect(read(long),predicate=lambda p: 'view' in rows(p)[0] and 'omitted' in path(rows(p)[0],'view').read_text().lower()))
    C('B2','read window',lambda: expect(read(f'{long} +40 20'),predicate=lambda p:rows(p)[0]['offset']==40 and rows(p)[0]['limit']==20))
    C('B3','read EOF',lambda: expect(read(f'{long} +9999 10'),1,lambda p:rows(p)[0]['error']=='offset beyond EOF'))
    C('B4','read missing',lambda: expect(read(tmp/'no-file'),1))
    C('B5','signatures',lambda: expect(read(f'{ROOT}/multi_cli/search.py signatures'),predicate=lambda p:'def ' in path(rows(p)[0],'read').read_text()))
    C('B6','read dedup',lambda: expect(ex('--read',f'id=b61 :: {long} +60 10','--read',f'id=b62 :: {long} +60 10'),predicate=lambda p:rows(p)[1]['read'].get('dup_of')=='b61'))
    C('C1','help',lambda: expect(se('--help'),predicate=lambda p:'Usage' in p.stdout))
    C('C2','tree',lambda: expect(ss('--pattern','alpha',flat=False),predicate=lambda p:'tree' in meta(p)))
    C('C3','flat',lambda: expect(ss('--pattern','alpha'),predicate=lambda p:all({'file','line','match'}<=set(r) for r in rows(p)) and bool(rows(p))))
    C('C4','OR patterns',lambda: expect(ss('--pattern','alpha','--pattern','omega'),predicate=lambda p:meta(p)['patterns']==2))
    C('C5','include',lambda: expect(ss('--pattern','alpha','--include','*.txt'),predicate=lambda p:all(r['file'].endswith('.txt') for r in rows(p))))
    C('C6','max per file',lambda: expect(ss('alpha','--max-per-file','1'),predicate=lambda p:len({r['file'] for r in rows(p)})==len(rows(p))))
    C('C7','max total',lambda: expect(ss('alpha','--max-total','2'),predicate=lambda p:len(rows(p))==2))
    C('C8','context',lambda: expect(ss('alpha','--context','1'),predicate=lambda p:any('ctx_before' in r and 'ctx_after' in r for r in rows(p))))
    C('C9','truncate',lambda: expect(ss('line','--truncate','20'),predicate=lambda p:all(len(r['match'])<=20 for r in rows(p))))
    C('C10','rank none',lambda: expect(ss('alpha','--rank','none'),predicate=lambda p:all('score' not in r for r in rows(p))))
    C('C11','rank bad',lambda: expect(ss('alpha','--rank','bad'),2))
    C('C12','tokenizer code',lambda: expect(ss('alpha','--tokenizer','code')))
    C('C13','tokenizer bad',lambda: expect(ss('alpha','--tokenizer','bad'),2))
    C('C14','top score',lambda: expect(ss('alpha','--top-score'),predicate=lambda p:'scores' in meta(p)))
    C('C15','output',lambda: expect(ss('alpha','--output',tmp/'matches.jsonl'),predicate=lambda p:(tmp/'matches.jsonl').is_file()))
    C('C16','results',lambda: expect(se('--results','--flat','refneedle-ok'),predicate=lambda p:any(r['file'].endswith('.stdout') for r in rows(p))))
    C('C17','missing root',lambda: expect(se('--pattern','alpha'),2))
    C('C18','missing pattern',lambda: expect(se('--root',T),2))
    C('C19','missing root directory',lambda: expect(se('--root',tmp/'missing','--pattern','alpha'),2))
    C('C20','root dot',lambda: expect(se('--root','.','--pattern','alpha',cwd=T),2))
    C('C21','no hits',lambda: expect(ss('no-such-needle-9183'),1))
    C('D1','positional',lambda: expect(ss('alpha')))
    C('D2','positional file',lambda: expect(ss('alpha',T/'a.txt',root=False),predicate=lambda p:all(r['file']==str(T/'a.txt') for r in rows(p))))
    C('D3','positional directory',lambda: expect(ss('alpha',T/'sub',root=False),predicate=lambda p:all('/sub/' in r['file'] for r in rows(p))))
    C('D4','-e repeated',lambda: expect(ss('-e','alpha','-e','omega'),predicate=lambda p:meta(p)['patterns']==2))
    C('D5','-e attached',lambda: expect(ss('-ealpha')))
    C('D6','-i',lambda: expect(ss('-i','OMEGA')))
    C('D7','case-sensitive upper',lambda: expect(ss('OMEGA'),1))
    def word():
        expect(ss('-w','alp'),1); expect(ss('-w','alpha'))
        return 'два вызова'
    C('D8','-w',word)
    C('D9','-F',lambda: expect(ss('-F','a.pha'),predicate=lambda p:all('a.pha' in r['match'] for r in rows(p))))
    C('D10','-x',lambda: expect(ss('-x','whole line here'),predicate=lambda p:all(r['match']=='whole line here' for r in rows(p))))
    C('D11','-n',lambda: expect(ss('-n','alpha')))
    C('D12','-H',lambda: expect(ss('-H','alpha')))
    C('D13','-c',lambda: expect(ss('-c','alpha'),predicate=lambda p:all('count' in r for r in rows(p))))
    C('D14','-l',lambda: expect(ss('-l','alpha'),predicate=lambda p:all(set(r)=={'file'} for r in rows(p))))
    C('D15','-o',lambda: expect(ss('-o','alp'),predicate=lambda p:all(r['match'].lower()=='alp' for r in rows(p))))
    C('D16','-v',lambda: expect(ss('-v','alpha'),predicate=lambda p:all('alpha' not in r['match'].lower() for r in rows(p))))
    C('D17','-A1 -B1',lambda: expect(ss('-A1','-B1','alpha'),predicate=lambda p:any('ctx_before' in r and 'ctx_after' in r for r in rows(p))))
    C('D18','-C2',lambda: expect(ss('-C2','alpha'),predicate=lambda p:any('ctx_before' in r and 'ctx_after' in r for r in rows(p))))
    C('D19','-r cwd',lambda: expect(ss('-r','alpha',root=False,cwd=T)))
    C('D20','-r dir',lambda: expect(ss('-r','alpha',T/'sub',root=False),predicate=lambda p:all('/sub/' in r['file'] for r in rows(p))))
    C('D21','exclude directory',lambda: expect(ss('--exclude','sub','alpha'),predicate=lambda p:all('/sub/' not in r['file'] for r in rows(p))))
    C('D22','exclude glob',lambda: expect(ss('--exclude=*.bin','alpha'),predicate=lambda p:all(not r['file'].endswith('.bin') for r in rows(p))))
    C('D23','-iw',lambda: expect(ss('-iw','OMEGA')))
    C('D24','--regexp=',lambda: expect(ss('--regexp=alpha')))
    C('D25','--',lambda: expect(ss('--','alpha')))
    C('D26','-h',lambda: expect(se('-h'),predicate=lambda p:'Usage' in p.stdout))
    C('D27','unknown -z',lambda: expect(ss('-z','alpha'),2))
    C('D28','-e missing',lambda: expect(ss('-e'),2))
    C('D29','context bad',lambda: expect(ss('alpha','--context','abc'),2))
    C('D30','pattern begins dash',lambda: expect(ss('--pattern','-x'),1))
    C('D31','smart case',lambda: expect(ss('alpha'),predicate=lambda p:any(r['match']=='ALPHA' for r in rows(p))))
    C('D32','no match',lambda: expect(ss('zzz-no-hit'),1))
    commands = [
        ('E1','git status','git status'), ('E2','git log','git log --oneline -5'),
        ('E3','git diff','git diff --stat'), ('E4','git branch','git branch --list'),
        ('E5','git stash','git stash list'), ('E6','git remote','git remote -v'),
        ('E7','git blame','git blame -L 1,2 -- multi_cli/cli.py'),
        ('E8','ls',f'ls -la {q(str(T))}'), ('E9','cat',f'cat {q(str(long))}'),
        ('E11','wc',f'wc -l {q(str(long))}'), ('E12','find',f'find {q(str(T))} -name "*.txt"'),
        ('E13','grep',f'grep -rn alpha {q(str(T))}'), ('E14','rg',f'rg alpha {q(str(T))}'),
        ('E15','pytest',f'{q(PYTHON)} -m pytest tests/test_config.py -q --no-cov'),
        ('E16','pytest empty',f'{q(PYTHON)} -m pytest tests/test_config.py -q --no-cov -k nohit'),
        ('E17','npm version','npm --version'), ('E18','npm ls','npm ls --depth=0'),
        ('E19','gh version','gh --version'), ('E20','curl version','curl --version'),
        ('E21','pip version','pip3 --version'), ('E22','cargo test','cargo test'),
        ('E23','docker ps','docker ps'), ('E24','kubectl','kubectl get pods'),
        ('E25','ruff',f'ruff check {q(str(tmp/"clean.py"))}'), ('E26','mypy',f'mypy --cache-dir {q(str(tmp/"mypy-cache"))} {q(str(tmp/"clean.py"))}')]
    for n,title,command in commands:
        tool = shlex.split(command)[0]
        # Отсутствие бинарника не доказывает работу его плагина.
        if not shutil.which(tool, path=ENV['PATH']):
            skip(n,title,f'{tool} отсутствует; плагин не проверен реальным инструментом')
            continue
        expected = 1 if n == 'E16' else 0
        cwd = tmp if n == 'E18' else ROOT
        C(n,title,lambda command=command,expected=expected,cwd=cwd,n=n: expect(ex(*cmd(command,n),cwd=cwd),expected,lambda p: len(rows(p))==1 and rows(p)[0]['status']==('ok' if expected==0 else 'error')))
        if n=='E9':
            C('E10','head и tail',lambda: [expect(ex(*cmd(f'{tool} -n 20 {q(str(long))}',f'e10{tool}'))) for tool in ('head','tail')] and '2 вызова')
    C('F1','bench help',lambda: expect(run('multi_cli.bench',['--help']),predicate=lambda p:'must_preserve' in p.stdout))
    C('F2','bench 12 задач',lambda: expect(run('multi_cli.bench',[ROOT/'benchmark/bench-tasks-sample.json']),predicate=lambda p:json.loads(p.stdout)['passed']==json.loads(p.stdout)['tasks']>=10))
    C('F3','bench baseline',lambda: expect(run('multi_cli.bench',[ROOT/'benchmark/bench-tasks-sample.json','--baseline',ROOT/'benchmark/bench-baseline-sample.json']),predicate=lambda p:'delta_pct' in json.loads(p.stdout)))
    C('F4','bench missing',lambda: expect(run('multi_cli.bench',[tmp/'no.json']),2))
    C('F5','hook disabled',lambda: expect(run('multi_cli.hooks',['post'],stdin='{}',env={'MULTI_CLI_HOOKS':'0'}),predicate=lambda p:not p.stdout))
    C('F6','hook enabled',lambda: expect(run('multi_cli.hooks',['post'],stdin=json.dumps({'tool_input':{'command':'git status'},'tool_response':{'stdout':'original tool output','stderr':'','exitCode':0}}),env={'MULTI_CLI_HOOKS':'1'}),predicate=lambda p:json.loads(p.stdout)['hook']=='multi-cli'))
    C('F7','hook invalid stdin',lambda: expect(run('multi_cli.hooks',['post'],stdin='{broken',env={'MULTI_CLI_HOOKS':'1'})))
    C('F8','hook usage',lambda: expect(run('multi_cli.hooks'),2))
    C('G1','dedup stdout',lambda: expect(ex(*cmd('echo unique-dedup-8463','g11'),*cmd('echo unique-dedup-8463','g12')),predicate=lambda p:rows(p)[1]['stdout'].get('dup_of')=='g11'))
    C('G2','small output',lambda: expect(ex(*cmd('echo hi')),predicate=lambda p:rows(p)[0]['status']=='ok'))
    C('G3','secrets in view',lambda: expect(ex(*cmd('echo api_key=SECRET123456789','g3'),),predicate=lambda p:'SECRET123456789' not in path(rows(p)[0],'view').read_text()))
    C('G4','gain metrics',lambda: expect(ex('--gain',*cmd('echo metrics')),predicate=lambda p:{'raw_tokens','view_tokens','saved','pct'} <= set(meta(p)['gain'])))
    failtest=tmp/'test_fails.py'; failtest.write_text('def test_fails():\n    assert False, "unique-sidecar-error"\n')
    C('G5','error sidecar',lambda: expect(ex(*cmd(f'{q(PYTHON)} -m pytest -q --no-cov {q(str(failtest))}','g5')),1,lambda p:bool(rows(p)[0].get('errors')) and Path(rows(p)[0]['errors']['file']).exists()))
    C('G6','denylist pipe',lambda: expect(ex(*cmd('git status | cat','g6')),0,lambda p:rows(p)[0]['cmd_executed']=='git status | cat' and any('skipped_rewrite:' in a for a in rows(p)[0]['processing']['applied'])))

    # Сравнения с GNU grep — проверяем семантику, а не только наличие флагов.
    parity = tmp/'parity.txt'
    parity.write_text('hit hit hit\n' + 'hit\n'*19 + 'nonmatching\n')
    def grep(*args):
        return subprocess.run(['grep', *map(str,args)], text=True, capture_output=True, timeout=10)
    C('X1','grep -o: все совпадения в строке',lambda: expect(ss('-o','hit',parity,'--rank','none','--max-per-file','100',root=False),predicate=lambda p:len(rows(p))==len(grep('-o','hit',parity).stdout.splitlines())))
    C('X2','grep -c: полный счётчик',lambda: expect(ss('-c','hit',parity,root=False),predicate=lambda p:rows(p)[0]['count']==int(grep('-c','hit',parity).stdout)))
    C('X3','grep -v: поздние строки',lambda: expect(ss('-v','hit',parity,root=False),predicate=lambda p:len(rows(p))==len(grep('-v','hit',parity).stdout.splitlines())))
    C('X4','grep --: паттерн с дефисом',lambda: expect(ss('--','-notfound'),1))
    C('X5','синтаксическая ошибка regex',lambda: expect(ss('('),2))
    C('X6','mode parallel allowlist',lambda: expect(ex('--mode','parallel',*cmd('git status','x61'),*cmd('git status','x62')),predicate=lambda p:len(rows(p))==2))
    C('X7','mode parallel отказ',lambda: expect(ex('--mode','parallel',*cmd('echo hello')),2))
    C('X8','--json',lambda: expect(ss('--json','alpha'),predicate=lambda p:bool(rows(p))))
    C('X9','--ignore-case long',lambda: expect(ss('--ignore-case','OMEGA')))
    C('X10','--word-regexp long',lambda: expect(ss('--word-regexp','alp'),1))
    C('X11','--fixed-strings long',lambda: expect(ss('--fixed-strings','a.pha')))
    C('X12','--whole-line long',lambda: expect(ss('--whole-line','whole line here')))
    C('X13','--only-matching long',lambda: expect(ss('--only-matching','alp'),predicate=lambda p:all(r['match'].lower()=='alp' for r in rows(p))))
    C('X14','--count long',lambda: expect(ss('--count','alpha'),predicate=lambda p:all('count' in r for r in rows(p))))
    C('X15','--files-with-matches long',lambda: expect(ss('--files-with-matches','alpha'),predicate=lambda p:all(set(r)=={'file'} for r in rows(p))))
    C('X16','--invert-match long',lambda: expect(ss('--invert-match','alpha'),predicate=lambda p:all('alpha' not in r['match'].lower() for r in rows(p))))
    C('X17','--recursive long',lambda: expect(ss('--recursive','alpha',root=False,cwd=T)))
    C('X18','--after-context long',lambda: expect(ss('--after-context','1','alpha'),predicate=lambda p:any('ctx_after' in r for r in rows(p))))
    C('X19','--before-context long',lambda: expect(ss('--before-context','1','alpha'),predicate=lambda p:any('ctx_before' in r for r in rows(p))))

    report = ['# 09. Отчёт subprocess-проверки справочника', '',
      'Запуск: `python scripts/smoke_reference.py` (тем же Python, где установлены зависимости).',
      'Каждый пункт — отдельный процесс CLI; рабочие файлы и spill в временном каталоге.',
      'PASS означает выполнение приведённого условия, а не доказательство всех комбинаций.',
      'SKIP означает, что бинарник отсутствует: поведение соответствующего плагина на реальном инструменте не проверено.', '',
      '| Пункт | Проверка | Результат | Детали |','|---|---|---|---|']
    for n,title,status,detail in results:
        detail = str(detail).replace('|','\\|').replace('\n',' ')[:800]
        report.append(f'| {n} | {title} | {status} | {detail} |')
    counts = {x:sum(1 for r in results if r[2]==x) for x in ('PASS','FAIL','SKIP')}
    report += ['', f"Итого: {len(results)} пунктов; PASS {counts['PASS']}, FAIL {counts['FAIL']}, SKIP {counts['SKIP']}.",
               '', 'Не охвачены все сочетания флагов, синтаксисов, вариантов конфигурации, версий ОС и внешних CLI. Данные являются smoke-проверкой, а не доказательством полной совместимости.',
               '', '## Важные выводы и границы', '',
               '- G3: `protected` сохраняет секрет в view; raw и командная строка также могут его содержать. Это тестовый маркер; не запускайте команды с настоящими секретами.',
               '- X1–X5 сравнивают выбранные случаи с GNU grep; актуальные статусы указаны в таблице. Аргументы и эталонные вызовы находятся в раннере.',
               '- Реальный вызов G6 выявил переписывание `git status | cat` с добавлением git-флагов к cat; добавлена защита и повторный вызов проходит.',
               '- F6 передаёт готовый tool_response в post-хук; отсутствие повторного исполнения проверяется отдельно в H01 и регрессионных тестах.',
               '- A13 проверяет исходное требование применения даты к произвольной команде: неподдерживаемая команда сейчас отклоняется до запуска (fail-closed), поэтому пункт остаётся FAIL. A14 и ряд E проверяют только успешный запуск, а не семантику атрибута или качество view; для E22–E24 нет соответствующих утилит в текущем окружении.',
               '- Bench использует синтетические задачи и baseline; он не подтверждает parity, качество реальных сценариев или эффект сжатия.', '']
    (ROOT/'benchmark/audits/09-reference-report.md').write_text('\n'.join(report),encoding='utf8')
    print(counts)
    for n,title,status,detail in results:
        if status != 'PASS': print(n,status,title,detail)
    sys.exit(1 if counts['FAIL'] else 0)

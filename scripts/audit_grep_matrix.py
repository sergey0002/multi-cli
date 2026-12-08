#!/usr/bin/env python3
"""Дифференциальная проверка комбинаций grep-флагов на двух реальных backend."""
from itertools import combinations
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
PY=sys.executable

def make_flags():
    bits=['-i','-w','-F','-x']
    for n in range(len(bits)+1):
        for c in combinations(bits,n):
            yield list(c)

def extract(p):
    objs=[json.loads(line) for line in p.stdout.splitlines() if line.strip()]
    return [o for o in objs if '_meta' not in o]

def run(args, env):
    return subprocess.run(args, env=env, cwd=tmp, capture_output=True, text=True, timeout=15)

with tempfile.TemporaryDirectory(prefix='multi-grep-matrix-') as d:
    tmp=Path(d); tree=tmp/'tree'; tree.mkdir()
    source=tree/'sample.txt'
    source.write_text('Alpha\nALPHA\nalpha\nprefix Alpha suffix\nAlphabeta\n[Alpha]\nAlpha: more\nAlpha Alpha\nnonmatching\n',encoding='utf8')
    env={**os.environ,'PYTHONPATH':str(ROOT),'MULTI_CLI_RESULTS':str(tmp/'spill'),
         'MULTI_CLI_CONFIG':str(tmp/'absent'), 'LC_ALL':'C.UTF-8'}
    grep=shutil.which('grep'); rg=shutil.which('rg')
    if not grep:
        raise SystemExit('Требуется GNU grep для сравнения')
    fallback=tmp/'fallback-bin'; fallback.mkdir(); (fallback/'grep').symlink_to(grep)
    backends=[('grep-fallback',str(fallback))]
    if rg: backends.insert(0,('rg',env.get('PATH','')))
    outcomes=[]
    for backend,path in backends:
        benv={**env,'PATH':path}
        for flags in make_flags():
            for mode in ('lines','invert','only','count'):
                mode_flags={'lines':[], 'invert':['-v'], 'only':['-o'], 'count':['-c']}[mode]
                opts=flags+mode_flags
                # The uppercase A disables smart-case by default, matching GNU grep.
                ref=run([grep,'-n',*opts,'-e','Alpha',str(source)],env)
                actual=run([PY,'-m','multi_cli.search','--root',str(tree), '--include','sample.txt',
                            '--flat','--rank','none','--max-per-file','100',*opts,'--pattern','Alpha'],benv)
                try:
                    rr=extract(actual)
                    if mode=='count':
                        expected=int(ref.stdout.strip().split(':')[-1])
                        got=rr[0].get('count') if rr else 0
                    else:
                        expected=[]
                        for line in ref.stdout.splitlines():
                            if ':' in line and line.split(':',1)[0].isdigit():
                                number,txt=line.split(':',1); expected.append((int(number),txt))
                            else:
                                # GNU grep 3.12 emits one extra unnumbered empty
                                # line per match for regex -w -x -o. It carries no
                                # line number, cannot be represented as a record,
                                # and rg does not produce it, so it is a backend
                                # artifact rather than an expected result.
                                if line:
                                    expected.append((None,line))
                        got=[(r['line'],r['match']) for r in rr]
                    ok=actual.returncode==ref.returncode and got==expected
                    detail='' if ok else f'grep rc={ref.returncode}, result={expected!r}; multi rc={actual.returncode}, result={got!r}'
                except Exception as e:
                    ok=False; detail=f'{type(e).__name__}: {e}; rc={actual.returncode}; output={actual.stdout[:200]!r}'
                outcomes.append((backend,' '.join(opts) or '(без флагов)',mode,'PASS' if ok else 'FAIL',detail))
    lines=['# 13. Матрица совместимости с GNU grep','',
        'Запуск: `.venv/bin/python scripts/audit_grep_matrix.py`. Сравнивает реальный GNU grep и multi-search на одном локальном файле для обоих backend.',
        'Проверяются все 16 сочетаний `-i/-w/-F/-x` с режимами строки, `-v`, `-o`, `-c` (64 случая на backend).',
        'Вход `Alpha` специально содержит заглавный символ, чтобы smart-case без `-i` совпадал с регистрозависимым grep. Лимит предварительной выборки повышен; проверяются код возврата и содержимое.',
        'Эти 128 случаев не покрывают все regex, контексты, длинные формы и версии программ. См. также [реестр багов](11-bug-reports.md).','',
        '| Backend | Аргументы | Режим | Статус | Расхождение |','|---|---|---|---|---|']
    for backend,opts,mode,status,detail in outcomes:
        esc=lambda s:str(s).replace('|','\\|').replace('\n',' ')[:1000]
        lines.append(f'| {backend} | `{esc(opts)}` | {mode} | {status} | {esc(detail)} |')
    for backend,_ in backends:
        part=[x for x in outcomes if x[0]==backend]
        passed=sum(x[3]=='PASS' for x in part)
        lines.append(f'\n**{backend}:** PASS {passed}, FAIL {len(part)-passed}, всего {len(part)}.')
    if not rg: lines.append('\n**rg:** SKIP — программа не найдена.')
    (ROOT/'benchmark/audits/13-grep-matrix.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    for backend,_ in backends:
        part=[x for x in outcomes if x[0]==backend]; passed=sum(x[3]=='PASS' for x in part)
        print(backend,'PASS',passed,'FAIL',len(part)-passed)
    sys.exit(any(x[3]=='FAIL' for x in outcomes))

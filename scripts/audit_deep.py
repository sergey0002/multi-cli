#!/usr/bin/env python3
"""Изолированный аудит граничных значений, каналов, плагинов и комбинаций."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
cases = []


def check(code, name, action):
    try:
        detail = action()
        cases.append((code, name, 'PASS', str(detail or '')))
    except Exception as e:
        cases.append((code, name, 'FAIL', f'{type(e).__name__}: {e}'))


def run(module, *args, config=None, extra_env=None, input=None):
    env = dict(ENV)
    if config is not None:
        cfg = tmp/'cfg.json'; cfg.write_text(json.dumps(config))
        env['MULTI_CLI_CONFIG'] = str(cfg)
    env.update(extra_env or {})
    return subprocess.run([PY, '-m', module, *map(str,args)], cwd=tmp, env=env,
                          input=input, text=True, capture_output=True, timeout=30)


def ex(*args, **kwargs): return run('multi_cli.exec', *args, **kwargs)
def se(*args, **kwargs): return run('multi_cli.search', *args, **kwargs)
def cmd(id, command): return ('--cmd', f'id={id} :: {command}')
def read(id, spec): return ('--read', f'id={id} :: {spec}')
def objs(p): return [json.loads(s) for s in p.stdout.splitlines() if s.strip()]
def rows(p): return [x for x in objs(p) if '_meta' not in x]
def meta(p): return next(x['_meta'] for x in objs(p) if '_meta' in x)
def assert_rc(p, rc=0):
    assert p.returncode == rc, f'rc={p.returncode}, ожидалось {rc}; stdout={p.stdout[:250]!r}; stderr={p.stderr[:200]!r}'
def text(row,key):
    path = (row.get(key) or {}).get('path')
    return Path(path).read_text(encoding='utf8',errors='replace') if path else ''
def quote(x): return shlex.quote(str(x))

with tempfile.TemporaryDirectory(prefix='multi-deep-') as d:
    tmp=Path(d); root=tmp/'tree'; root.mkdir()
    cfg_default={'dedup':{'enabled':False}}
    ENV={**os.environ, 'MULTI_CLI_RESULTS':str(tmp/'spill'), 'MULTI_CLI_CONFIG':str(tmp/'none'),
         'MULTI_CLI_HOOKS':'0', 'MULTI_CLI_ROW':'full', 'PYTHONPATH':str(ROOT),
         'PATH':str(Path(PY).parent)+os.pathsep+os.environ.get('PATH',''),
         'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':str(tmp/'no-global'), 'GIT_TERMINAL_PROMPT':'0'}
    f=root/'sample.txt'; f.write_text('alpha\nsecond\nALPHA\nlast\n')
    def search(*args, **kw): return se('--root',root,'--flat','--rank','none','--max-per-file','100',*args,**kw)

    # Контракт вывода и команд exec.
    def d01():
        p=ex('--raw',*cmd('bytes',"printf '\\000\\377A'"),config=cfg_default); assert_rc(p)
        path=Path(rows(p)[0]['stdout']['path']); data=path.read_bytes()
        assert data == b'\0\xffA',f'получены байты {data!r}, ожидалось b"\\x00\\xffA"'
    check('D01','--raw: сохранение произвольных байтов stdout',d01)
    def d02():
        p=ex('--detail','full','--raw',*cmd('fullbytes',"printf '\\000A'"),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert r['stdout_text']=='\x00A', repr(r.get('stdout_text'))
    check('D02','--detail full --raw: NUL',d02)
    def d03():
        p=ex('--filter','|absent-token',*cmd('filterempty',"printf 'one\\ntwo\\n'"),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert r['filter']['matched']==0
        assert r.get('view') and text(r,'view')=='',f'нулевой результат фильтра не представлен отдельным пустым view: {r}'
    check('D03','--filter без совпадений: пустой view',d03)
    def d04():
        source=tmp/'errorlines.txt'; source.write_text(''.join(f'ERROR: issue-{i:02d}\n' for i in range(20)))
        p=ex('--filter','|no-such-text',*cmd('errcap',f'cat {quote(source)}'),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; v=text(r,'view')
        assert v == '', f'неподходящие строки появились во view: {v!r}'
        sidecar=Path(r['errors']['file']).read_text()
        assert all(f'ERROR: issue-{i:02d}' in sidecar for i in range(20)), 'неполный errors sidecar'
        return 'strict filter пуст; все ошибки доступны в sidecar (summary во view нарушила бы фильтр)'
    check('D04','strict filter и полный errors sidecar',d04)
    def d05():
        f=tmp/'data.json'; f.write_text(json.dumps([{'id':'a','cmd':'printf a'},{'id':'b','file':str(root/'sample.txt'),'offset':2,'limit':1}]))
        p=ex('--input',f,config=cfg_default); assert_rc(p); r=rows(p)
        assert len(r)==2 and text(r[0],'stdout')=='a' and text(r[1],'read')=='second\n',repr(r)
    check('D05','--input: JSON cmd+read с offset и limit',d05)
    def d06():
        p=ex('--timeout','0',*cmd('timeout0','sleep 1'),config=cfg_default); assert_rc(p); assert not rows(p)[0]['timeout']; return '0 отключает ограничение времени'
    check('D06','--timeout 0: фактическое поведение',d06)
    def d07():
        p=ex('--timeout','-1',*cmd('timeoutneg','echo ok'),config=cfg_default); assert_rc(p,2)
    check('D07','--timeout отрицательный отклоняется',d07)
    def d08():
        p=ex('--attr','badattr',*cmd('badattr','echo okay'),config=cfg_default); assert_rc(p,2)
    check('D08','--attr без = отклоняется',d08)
    def d09():
        p=ex('--cmd','id= :: echo okay',config=cfg_default); assert_rc(p,2)
    check('D09','--cmd с пустым id отклоняется',d09)
    def d10():
        p=ex('--detail','full',*read('fulldoc',str(f)),config=cfg_default); assert_rc(p)
        assert rows(p)[0].get('read_text')=='alpha\nsecond\nALPHA\nlast\n',f'нет полного read_text: {rows(p)[0]}'
    check('D10','--detail full для --read',d10)
    def d11():
        p=ex('--detail','preview',*read('previewdoc',str(f)),config=cfg_default); assert_rc(p)
        assert 'preview' in rows(p)[0],f'нет preview: {rows(p)[0]}'
    check('D11','--detail preview для --read',d11)
    def d12():
        f=tmp/'plain.txt'; f.write_text('nothing symbolic\n')
        p=ex('--symbols',f); assert_rc(p,0)
        assert meta(p)['total']==0
    check('D12','--symbols для файла без символов',d12)
    def d13():
        f=tmp/'methods.ts'; f.write_text('class Thing {\n  public run() {\n  }\n  private stop() {\n  }\n}\n')
        p=ex('--symbols',f); assert_rc(p)
        names={r['name'] for r in rows(p)}
        assert {'run','stop'}<=names,f'считаны только {names}'
    check('D13','--symbols методы public/private',d13)
    def d14():
        f=tmp/'manysymbols.py'; f.write_text(''.join(f'def func{i}(): pass\n' for i in range(5001)))
        p=run('multi_cli.symbols',f); assert_rc(p)
        m=meta(p); assert m.get('truncated') or m.get('total')==5001, f'без маркера: {m}'
    check('D14','ограничение symbols 5000 отмечено явно',d14)
    def d15():
        p=ex(*cmd('cap','echo hello'),config={'max_output_tokens':16,'dedup':{'enabled':False}}); assert_rc(p)
        n=len(p.stdout.encode()); assert n<=64,f'{n} байт при лимите 16*4=64'
    check('D15','max_output_tokens: жёсткий размер stdout',d15)
    def d16():
        p=ex(*cmd('rawcheck','echo hello'),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert not r.get('view')
        metric=next((tmp/'spill'/'_metrics').glob('*.jsonl')).read_text().splitlines()
        entry=next(json.loads(x) for x in reversed(metric)
                   if json.loads(x).get('id')=='rawcheck' and 'tokens_saved' in json.loads(x))
        assert entry['tokens_saved']==0,f'засчитана экономия при отсутствии view: {entry}'
    check('D16','_metrics: нет экономии если view отсутствует',d16)
    def d17():
        p=ex('--mode','parallel',*cmd('pa','cat '+quote(f)),*cmd('pb','cat '+quote(f)),config=cfg_default); assert_rc(p)
        rr=rows(p); assert [r['id'] for r in rr]==['pa','pb'] and all(text(r,'stdout')==f.read_text() for r in rr)
    check('D17','parallel: порядок и содержимое',d17)
    def d18():
        f=tmp/'bad.json'; f.write_text(json.dumps([{'id':'x','file':str(root/'sample.txt'),'offset':'oops','limit':'invalid'}]))
        p=ex('--input',f,config=cfg_default); assert_rc(p,2)
    check('D18','--input невалидные offset/limit',d18)
    def d19():
        p=ex('--mode','parallel',*cmd('a','cat '+quote(f)),*cmd('b','cat '+quote(f)),config={'parallel_workers':-1,'dedup':{'enabled':False}})
        assert_rc(p,2)
    check('D19','parallel_workers: отрицательное значение',d19)

    # Семантические различия grep и движков.
    def d20():
        f=root/'mix.txt'; f.write_text('ALPHA\n')
        p=search('--include','mix.txt','-v','-e','alpha','-e','NOMATCH'); f.unlink(); assert_rc(p)
        assert rows(p)[0]['match']=='ALPHA',p.stdout
    check('D20','-v и smart-case с несколькими паттернами',d20)
    def d21():
        p=search('-o','z*'); assert_rc(p)
        assert all(r['match'] for r in rows(p)), f'пустые -o: {rows(p)}'
    check('D21','-o не выдаёт пустые совпадения',d21)
    def d22():
        p=search('-w','alpha'); assert_rc(p)
        assert all(r['match'].lower()=='alpha' for r in rows(p)),repr(rows(p))
    check('D22','-w на границах слова',d22)
    def d23():
        p=search('--include','sample.txt','-e','alpha','-e','last'); assert_rc(p)
        assert {r['match'] for r in rows(p)}=={'alpha','ALPHA','last'},repr(rows(p))
    check('D23','повтор -e: OR и smart-case',d23)
    def d24():
        p=search('--context','-1','alpha'); assert_rc(p,2)
    check('D24','контекст отрицательный отклоняется',d24)
    def d25():
        p=search('--truncate','-1','alpha'); assert_rc(p,2)
    check('D25','truncate отрицательный отклоняется',d25)
    def d26():
        p=search('--max-total','-1','alpha'); assert_rc(p,2)
    check('D26','max-total отрицательный отклоняется',d26)
    def d27():
        p=se('--root',root,'--flat','--rank','none','--include','sample.txt','--output',tmp/'result.jsonl','alpha'); assert_rc(p)
        v=[json.loads(x) for x in (tmp/'result.jsonl').read_text().splitlines()]
        assert v==rows(p),f'файл и inline отличаются: {v} != {rows(p)}'
    check('D27','--output соответствует inline',d27)
    def d28():
        other=tmp/'other'; other.mkdir(); (other/'one').write_text('alpha\n')
        p=se('--root',root,'--root',other,'--flat','alpha'); assert_rc(p)
        assert all(r['file'].startswith(str(other)) for r in rows(p))
        return 'повторяемый --root: последний wins'
    check('D28','повторный --root: проверка фактического поведения',d28)
    def d29():
        p=search('--include','sample.txt','-i','--fixed-strings','alpha'); assert_rc(p)
        assert [r['match'] for r in rows(p)]==['alpha','ALPHA']
    check('D29','-i + --fixed-strings + --include',d29)
    def d30():
        p=search('--include','sample.txt','--count','--max-total','1','alpha'); assert_rc(p)
        assert rows(p)[0]['count']==2
    check('D30','--count не ограничен max-total',d30)
    def d31():
        f=tmp/'missing'; p=se('--flat','--root',f,'alpha'); assert_rc(p,2)
    check('D31','несуществующий --root',d31)
    def d32():
        p=search('--after-context=1','alpha'); assert_rc(p)
        assert any('ctx_after' in r for r in rows(p))
    check('D32','--after-context=1',d32)
    def d33():
        p=search('--exclude=*.txt','alpha'); assert_rc(p,1)
    check('D33','--exclude=*.txt',d33)

    # Метрики и ошибки аргументов benchmark.
    def d34():
        t=tmp/'tasks.json'; t.write_text(json.dumps([{'id':'single','cmd':'printf benchmark','must_preserve':['benchmark']}]))
        p=run('multi_cli.bench',t,'--unknown'); assert_rc(p,2)
    check('D34','bench не принимает неизвестный флаг',d34)
    def d35():
        t=tmp/'tasks2.json'; t.write_text(json.dumps([{'id':'badmust','cmd':'echo a','must_preserve':'zz'}]))
        p=run('multi_cli.bench',t); assert_rc(p,2)
    check('D35','bench валидирует тип must_preserve',d35)
    def d36():
        p=run('multi_cli.hooks','post',extra_env={'MULTI_CLI_HOOKS':'1'},input=json.dumps({'tool_input':[]})); assert_rc(p)
    check('D36','post fail-open с tool_input=list',d36)
    def d37():
        p=run('multi_cli.hooks','pre',extra_env={'MULTI_CLI_HOOKS':'1'},input=json.dumps({'tool_input':'wrong'})); assert_rc(p)
    check('D37','pre fail-open с tool_input=str',d37)

    def d38():
        f=tmp/'test_many_errors.py'
        f.write_text(''.join(f'def test_case_{i}():\n    assert False, "ERROR: unique-{i:02d}"\n' for i in range(20)))
        p=ex('--filter','|no-match-whatsoever',*cmd('pytesterrors',f'{quote(PY)} -m pytest -q --no-cov --tb=short {quote(f)}'),config=cfg_default)
        assert_rc(p,1)
        r=rows(p)[0]; assert r.get('errors') and Path(r['errors']['file']).is_file()
        v=text(r,'view'); n=sum(1 for line in v.splitlines() if 'ERROR: unique-' in line)
        assert n<=10, f'error-плагин {r["processing"]["plugin"]}: {n} строк inline; view={v[:600]!r}'
    check('D38','pytest: лимит 10 ошибок inline',d38)

    def d39():
        p=ex('--filter','|KEEP',*cmd('strictfilter',"printf 'KEEP yes\\nERROR: drop-me\\n'"),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert r['filter']['matched']==1
        v=text(r,'view'); assert 'drop-me' not in v, f'строка вне фильтра попала в view: {v!r}'
    check('D39','--filter строгий: только совпавшие строки',d39)
    def d40():
        p=ex('--detail','preview','--filter','|KEEP',*cmd('previewfilter',"printf 'KEEP yes\\nDROP no\\n'"),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; v=text(r,'view'); pr=r.get('preview',{})
        assert 'KEEP yes' in v and 'DROP no' not in v and 'DROP no' not in json.dumps(pr), f'preview не соответствует отфильтрованному view: view={v!r}, preview={pr!r}'
    check('D40','--detail preview использует отфильтрованный view',d40)

    # Проверки фактически поставляемых shell/console entry points.
    def shell(script,*args,env=None):
        return subprocess.run([str(ROOT/script),*map(str,args)],cwd=tmp,env={**ENV,**(env or {})},capture_output=True,text=True,timeout=30)
    def d41():
        p=shell('multi-exec.sh',*cmd('wrap','echo wrapper'),env={'PATH':str(Path(PY).parent)+os.pathsep+ENV['PATH']}); assert_rc(p)
        assert text(rows(p)[0],'stdout')=='wrapper\n'
    check('D41','multi-exec.sh реальный запуск',d41)
    def d42():
        p=shell('multi-search.sh','--root',root,'--flat','alpha',env={'PATH':str(Path(PY).parent)+os.pathsep+ENV['PATH']}); assert_rc(p)
        assert any(r['match']=='alpha' for r in rows(p))
    check('D42','multi-search.sh реальный запуск',d42)
    def d43():
        p=search('--filter','|alpha','alpha'); assert_rc(p)
    check('D43','multi-search --filter из плана',d43)
    def d44():
        p=search('--since','2020-01-01','alpha'); assert_rc(p)
    check('D44','multi-search --since из плана',d44)
    def d45():
        big=tmp/'expand-data'; big.write_text(''.join(f'expand-line-{i}\n' for i in range(300)))
        p=ex(*cmd('expandfull',f'cat {quote(big)}'),config=cfg_default); assert_rc(p)
        assert rows(p)[0].get('view'), 'тест требует созданного view'
        x=ex('--expand','expandfull',config=cfg_default); assert_rc(x)
        assert x.stdout==big.read_text(),f'--expand выдаёт view, не stdout; len={len(x.stdout)} из {len(big.read_text())}'
    check('D45','--expand выдаёт полный stdout',d45)
    def d46():
        p=ex(*cmd('dupfirst','printf duplicate-expand-721'),*cmd('dupsecond','printf duplicate-expand-721')); assert_rc(p)
        assert rows(p)[1]['stdout'].get('dup_of')=='dupfirst'
        x=ex('--expand','dupsecond'); assert_rc(x)
        assert x.stdout=='duplicate-expand-721'
    check('D46','--expand разрешает dup_of',d46)
    def d47():
        p=ex('--filter','|alpha',*read('readfiltered',f),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert r.get('filter') and r['filter']['matched']==1, f'фильтр проигнорирован для read: {r}'
    check('D47','--filter для --read',d47)
    def d48():
        p=ex('--raw',*read('readraw',f),config=cfg_default); assert_rc(p)
        r=rows(p)[0]; assert not r.get('view'), f'под --raw создано view: {r.get("processing")}'
    check('D48','--raw bypass для --read',d48)
    def d49():
        p=ex('--expand','expandfull','--view',config=cfg_default); assert_rc(p)
    check('D49','--expand --view из плана',d49)

    def d50():
        p=search('--until','2100-01-01','alpha'); assert_rc(p)
    check('D50','multi-search --until из плана',d50)

    def d51():
        f=tmp/'order.txt'; f.write_text('before\n')
        p=ex('--mode','sequential',*read('orderread',f),*cmd('orderwrite',f'printf after > {quote(f)}'),config=cfg_default); assert_rc(p)
        rr=rows(p); observed=next(r for r in rr if r['id']=='orderread')
        assert [r['id'] for r in rr]==['orderread','orderwrite'] and text(observed,'read')=='before\n', f'порядок: {[r["id"] for r in rr]}, прочитано {text(observed,"read")!r}'
    check('D51','sequential: порядок чередования --read и --cmd',d51)

    stats={x:sum(1 for c in cases if c[2]==x) for x in ('PASS','FAIL')}
    out=['# 12. Проверка границ и комбинаций CLI', '',
         'Запуск: `.venv/bin/python scripts/audit_deep.py`. Все операции выполняются во временном каталоге; никакой сети.',
         'FAIL — расхождение с указанным ожидаемым контрактом (для запланированных возможностей — с планом).', '',
         '| ID | Проверка | Статус | Детали |','|---|---|---|---|']
    for code,name,status,detail in cases:
        safe=lambda s:str(s).replace('|','\\|').replace('\n',' ')[:1200]
        out.append(f'| {code} | {safe(name)} | {status} | {safe(detail)} |')
    out += ['',f"Итого: {len(cases)}; PASS {stats['PASS']}, FAIL {stats['FAIL']}.",
            '', 'Прежнее ожидание D04 требовало маркер «ещё» во view при фильтре без совпадений, что противоречит строгому фильтру formats §11. Теперь D04 проверяет пустой view и полноту sidecar; D38 проверяет отдельный лимит, а I07 — лимит без фильтра. Это изменение ожидания, а не доказательство общего лимита для всех сочетаний.', '', 'Результаты не означают, что все комбинации флагов, среды и версии внешних инструментов исчерпаны.', '']
    (ROOT/'benchmark/audits/12-deep-audit.md').write_text('\n'.join(out),encoding='utf8')
    print(stats)
    for code,name,status,detail in cases:
        if status=='FAIL': print(code,name,detail)
    sys.exit(bool(stats['FAIL']))

#!/usr/bin/env python3
"""Реальные локальные Rust/Go/kubectl и необязательные read-only GitHub API.

Все файлы и кэши — во временном каталоге; cargo и go запускаются offline.
--github разрешает только фиксированные read-only запросы к публичному cli/cli.
Зависимости в .venv-rivals не являются частью репозитория. Отчёт: benchmark/audits/14-integration-audit.md.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--github', action='store_true', help='разрешить read-only публичные GitHub API')
args = parser.parse_args()
results = []
def check(label, fn):
    try:
        result = fn()
        results.append((label, 'PASS', str(result or 'ok')))
    except Exception as e:
        results.append((label, 'FAIL', f'{type(e).__name__}: {e}'))
def skip(label, reason): results.append((label, 'SKIP', reason))

with tempfile.TemporaryDirectory(prefix='multi-integration-') as d:
    t = Path(d)
    paths = [ROOT/'.venv-rivals/rust/toolchain/bin', ROOT/'.venv-rivals/go/node_modules/@ttsc/linux-x64/bin/go/bin', ROOT/'.venv-rivals/kubectl/bin', Path(sys.executable).parent]
    env = {**os.environ, 'PYTHONPATH': str(ROOT), 'MULTI_CLI_RESULTS': str(t/'results'), 'MULTI_CLI_CONFIG': str(t/'config.json'), 'MULTI_CLI_HOOKS': '0', 'MULTI_CLI_ROW': 'full', 'PATH': os.pathsep.join([*(str(p) for p in paths),os.environ.get('PATH','')]), 'CARGO_NET_OFFLINE':'true', 'CARGO_HOME': str(t/'cargo-home'), 'CARGO_TARGET_DIR': str(t/'target'), 'GOPROXY':'off', 'GOSUMDB':'off', 'GOTOOLCHAIN':'local', 'GOCACHE':str(t/'go-cache'), 'KUBECONFIG':str(t/'missing-kubeconfig'), 'HOME':str(t/'home')}
    # gh авторизация считывается из исходного HOME; не выводить креденшалы.
    gh_env = {**env, 'HOME':os.environ.get('HOME','')}
    (t/'config.json').write_text('{"dedup":{"enabled":false}}')
    def proc(argv, cwd=t, github=False, timeout=90):
        return subprocess.run(argv, cwd=cwd, env=gh_env if github else env, text=True, capture_output=True, timeout=timeout)
    seq = [0]
    def execute(command, cwd=t, github=False):
        seq[0] += 1
        p=proc([sys.executable, '-m', 'multi_cli.exec', '--cmd', f'id=i{seq[0]} :: {command}'], cwd, github)
        try: row=json.loads(p.stdout.splitlines()[0])
        except (IndexError, ValueError): raise AssertionError(f'нет JSON row; rc={p.returncode}; stderr={p.stderr[:250]!r}')
        def read(key):
            file=(row.get(key) or {}).get('path')
            return Path(file).read_text(errors='replace') if file else ''
        row['_out']=read('stdout'); row['_err']=read('stderr'); row['_view']=read('view')
        return p, row
    def require(p, row, plugin, exit_status=0):
        assert row.get('processing',{}).get('plugin') == plugin, f'неверный плагин: {row.get("processing")}'
        assert row.get('exit') == exit_status and p.returncode == (0 if exit_status==0 else 1), f'rc={p.returncode}, row.exit={row.get("exit")}, err={row["_err"][:300]!r}'
    def view_or_out(row): return row['_view'] if row.get('view') else row['_out']
    rust=t/'rust'; (rust/'src').mkdir(parents=True)
    (rust/'Cargo.toml').write_text('[package]\nname="auditrust"\nversion="0.1.0"\nedition="2021"\n')
    lib=rust/'src/lib.rs'; lib.write_text('#[test]\nfn works() { assert_eq!(1,1); }\n')
    go=t/'go'; go.mkdir(); (go/'go.mod').write_text('module example.invalid/audit\n\ngo 1.20\n')
    gofile=go/'audit_test.go'; gofile.write_text('package audit\nimport "testing"\nfunc TestWorks(t *testing.T) {}\n')
    if shutil.which('cargo',path=env['PATH']):
        def cargo_pass():
            p,r=execute('cargo test --offline',rust); require(p,r,'test/cargo-test'); assert 'test result: ok' in view_or_out(r); return 'тест и итог сохранены'
        check('I01 cargo test успех',cargo_pass)
        def cargo_fail():
            lib.write_text('#[test]\nfn fail() { assert_eq!(1, 2, "unique_cargo_failure_detail"); }\n')
            p,r=execute('cargo test --offline',rust); require(p,r,'test/cargo-test',101)
            assert 'unique_cargo_failure_detail' in r['_out'], 'маркер отсутствует и в stdout'
            assert 'unique_cargo_failure_detail' in view_or_out(r), f'диагностика пропала из view: {r["_view"][:500]!r}'
            assert r.get('errors'), 'нет sidecar'; return 'диагностика и sidecar сохранены'
        check('I02 cargo test ошибка и диагностика',cargo_fail)
        def cargo_build_err():
            lib.write_text('fn broken() { let x: i32 = "unique_compile_detail"; }\n')
            p,r=execute('cargo build --offline',rust); require(p,r,'build/cargo-build',101)
            assert 'unique_compile_detail' in r['_err'], 'маркер отсутствует в stderr'
            assert 'unique_compile_detail' in view_or_out(r), f'контекст компилятора не попал в view; view={r["_view"][:600]!r}'
            return 'контекст ошибки компилятора сохранён'
        check('I03 cargo build ошибка и контекст stderr',cargo_build_err)
        def clippy_err():
            lib.write_text('pub fn broken() { let x: i32 = "unique_clippy_detail"; }\n')
            p,r=execute('cargo clippy --offline',rust); require(p,r,'lint/clippy',101)
            assert 'unique_clippy_detail' in r['_err'], 'нет маркера в stderr'
            assert 'unique_clippy_detail' in view_or_out(r), f'контекст stderr не попал в view; view={r["_view"][:600]!r}'
            return 'контекст ошибки clippy сохранён'
        check('I04 clippy ошибка и контекст stderr',clippy_err)
    else:
        for i in range(1,5): skip(f'I{i:02} cargo/clippy','компилятор отсутствует')
    if shutil.which('go',path=env['PATH']):
        def go_pass():
            p,r=execute('go test -v ./...',go); require(p,r,'test/go-test')
            assert 'TestWorks' in r['_out']; assert 'TestWorks' in view_or_out(r), f'имя успешного теста потеряно из -v view: {r["_view"]!r}'
            return 'verbose тест сохранён'
        check('I05 go test -v сохраняет имя теста',go_pass)
        def go_fail():
            gofile.write_text('package audit\nimport "testing"\nfunc TestFail(t *testing.T) { t.Fatal("unique_go_failure_detail") }\n')
            p,r=execute('go test ./...',go); require(p,r,'test/go-test',1)
            assert 'unique_go_failure_detail' in r['_out'], 'нет маркера в stdout'
            assert 'unique_go_failure_detail' in view_or_out(r), f'контекст теста пропал: {r["_view"]!r}'
            assert r.get('errors'), 'нет sidecar'; return 'диагностика и sidecar сохранены'
        check('I06 go test ошибка сохраняет сообщение',go_fail)
        def go_many():
            gofile.write_text('package audit\nimport "testing"\n'+''.join(f'func TestFail{i}(t *testing.T) {{ t.Fatal("marker_{i}") }}\n' for i in range(15)))
            p,r=execute('go test ./...',go); require(p,r,'test/go-test',1)
            view=r['_view']; assert r.get('errors'), 'нет sidecar'; n=sum(1 for line in view.splitlines() if re.search(r'--- FAIL: TestFail\d+',line))
            assert n <= 10, f'{n} строк ошибок inline; sidecar={r["errors"]["count"]}'
            return f'{n} строк ошибок inline'
        check('I07 go test максимум 10 ошибок inline',go_many)
    else:
        for i in range(5,8): skip(f'I{i:02} go','компилятор отсутствует')
    if shutil.which('kubectl',path=env['PATH']):
        def kube_version():
            p,r=execute('kubectl version --client'); require(p,r,'docker/kubectl'); assert 'Client Version:' in view_or_out(r); return 'client version сохранена; кластер не нужен'
        check('I08 kubectl client version',kube_version)
        def kube_error():
            p,r=execute('kubectl --server=http://127.0.0.1:1 --request-timeout=1s get pods'); require(p,r,'docker/kubectl',1)
            assert 'refused' in r['_err'].lower(); assert 'refused' in view_or_out(r).lower(), f'ошибка соединения осталась только в stderr; view={r["_view"]!r}'
            return 'диагностика соединения видима'
        check('I09 kubectl ошибка соединения',kube_error)
    else:
        skip('I08 kubectl client version','kubectl отсутствует'); skip('I09 kubectl ошибка соединения','kubectl отсутствует')
    def json_many():
        fixture=t/'large.json'; payload=[{'id':i,'name':f'item_{i}'} for i in range(65)]
        fixture.write_text(json.dumps(payload))
        p,r=execute(f'{shlex.quote(sys.executable)} -c {shlex.quote("import pathlib; print(pathlib.Path(" + repr(str(fixture)) + ").read_text())")}'); require(p,r,'generic')
        shown=json.loads(view_or_out(r))
        assert len(shown)==len(payload), f'JSON array: stdout {len(payload)}, view {len(shown)}, без указания усечения'
        return f'сохранены все {len(payload)} элементов'
    check('I15 generic JSON не обрезает список молча',json_many)
    def json_fields():
        fixture=t/'fields.json'; payload={'name':'public','full_name':'owner/public','description':'unique_required_description','size':123}
        fixture.write_text(json.dumps(payload)); p,r=execute(f'cat {shlex.quote(str(fixture))}'); require(p,r,'read/cat')
        shown=json.loads(view_or_out(r)); missing=[k for k in payload if k not in shown]
        assert not missing, f'удалены непустые пользовательские поля {missing}, без указания обрезки'
        return 'все поля сохранены'
    check('I16 generic JSON сохраняет значимые поля',json_fields)
    def cat_json_valid():
        fixture=t/'longcat.json'; fixture.write_text(json.dumps([{'id':i,'name':f'item_{i}'} for i in range(65)]))
        p,r=execute(f'cat {shlex.quote(str(fixture))}'); require(p,r,'read/cat')
        try: json.loads(view_or_out(r))
        except ValueError as exc: raise AssertionError(f'view невалиден как JSON: {exc}; последние символы {view_or_out(r)[-60:]!r}') from exc
        return 'view является валидным JSON'
    check('I17 cat длинный JSON сохраняет синтаксис',cat_json_valid)
    def false_error():
        p,r=execute("printf 'title: improve error handling in docs\\n'"); require(p,r,'generic')
        assert r['status']=='ok' and 'improve error handling' in r['_out']
        assert not r.get('errors'), f'успешный обычный текст размечен как ошибка: {r.get("errors")}'
        return 'ложного error-sidecar нет'
    check('I18 success обычный текст не объявляется ошибкой',false_error)

    if args.github and shutil.which('gh',path=env['PATH']):
        # Фиксированные read-only запросы к публичному проекту; отсутствие сети/авторизации — SKIP.
        probe=proc(['gh','api','repos/cli/cli','--jq','.full_name'],github=True)
        if probe.returncode:
            for name in ['I10 gh api','I11 gh pr list таблица','I12 gh pr list JSON','I13 gh run list','I14 gh run view']:
                skip(name,'GitHub API недоступен; см. gh auth/network в текущей среде')
        else:
            def gh_api():
                p,r=execute('gh api repos/cli/cli',github=True); require(p,r,'gh/api'); assert 'cli/cli' in r['_out'], 'full_name отсутствует в ответе API'; assert 'cli/cli' in view_or_out(r), f'поле full_name удалено из view: {view_or_out(r)[:350]!r}'; return 'публичные метаданные получены'
            check('I10 gh api',gh_api)
            def gh_pr():
                p,r=execute('gh pr list --repo cli/cli --limit 30',github=True); require(p,r,'gh/pr')
                raw=[x for x in r['_out'].splitlines() if re.match(r'^\d+\s',x)]
                assert raw, 'в API сейчас нет PR; повторить позднее'
                rendered=view_or_out(r); missing=[x.split()[0] for x in raw if not re.search(r'(?<!\d)'+re.escape(x.split()[0])+r'(?!\d)',rendered)]
                assert not missing, f'в stdout {len(raw)} PR, во view отсутствуют {len(missing)} идентификаторов; первые: {missing[:5]}'
                return f'{len(raw)} PR сохранены'
            check('I11 gh pr list таблица',gh_pr)
            def gh_pr_json():
                p,r=execute('gh pr list --repo cli/cli --limit 30 --json number,title,state',github=True); require(p,r,'gh/pr')
                raw=json.loads(r['_out']); assert raw, 'API вернул пустой список PR'
                rendered=view_or_out(r); missing=[x['number'] for x in raw if str(x['number']) not in rendered]
                assert not missing, f'в stdout {len(raw)} PR, во view отсутствуют {len(missing)} идентификаторов; первые: {missing[:5]}'
                try: parsed=json.loads(rendered)
                except ValueError as exc: raise AssertionError(f'view не является JSON; ошибки recovery/summary добавлены к данным: {str(exc)}') from exc
                assert isinstance(parsed,list) and all(all(k in x for k in ('number','title','state')) for x in parsed), 'отсутствуют запрошенные поля'
                return f'{len(raw)} PR сохранены как JSON'
            check('I12 gh pr list JSON',gh_pr_json)
            def gh_run_list():
                p,r=execute('gh run list --repo cli/cli --limit 30',github=True); require(p,r,'gh/run')
                raw=r['_out'].splitlines(); assert raw, 'список workflow пуст'
                ids=[parts[6] for line in raw if len(parts:=line.split('\t'))>=7 and parts[6].isdigit()]
                assert ids, 'не удалось извлечь id из таблицы gh'
                missing=[i for i in ids if i not in view_or_out(r)]
                assert not missing, f'по плану список включает все run; в stdout {len(ids)}, отсутствуют во view {len(missing)}'
                return f'{len(ids)} run сохранены'
            check('I13 gh run list',gh_run_list)
            def gh_run_view():
                listing=proc(['gh','run','list','--repo','cli/cli','--limit','1','--json','databaseId'],github=True)
                runs=json.loads(listing.stdout); assert runs, 'нет runs'; rid=int(runs[0]['databaseId'])
                p,r=execute(f'gh run view {rid} --repo cli/cli',github=True); require(p,r,'gh/run-view')
                assert str(rid) in r['_out'] or r['_out'].strip(), 'пустой stdout run view'
                assert 'no failed runs' not in view_or_out(r) or 'no failed runs' in r['_out'], f'детали отдельного run заменены утверждением no failed runs: {r["_view"][:400]!r}'
                return 'содержимое run view не заменено ложной сводкой'
            check('I14 gh run view',gh_run_view)
    else:
        for name in ['I10 gh api','I11 gh pr list таблица','I12 gh pr list JSON','I13 gh run list','I14 gh run view']:
            skip(name,'нет gh или не указан --github (доступ к сети)')

counts={s:sum(x[1]==s for x in results) for s in ('PASS','FAIL','SKIP')}
lines=['# 14. Аудит реальных интеграций и содержимого view','',
       'Rust/Go — локальные offline fixtures; kubectl — клиент и заведомо недоступный loopback-порт, без кластера; gh — read-only запросы к публичному cli/cli только с `--github`.',
       'Все файлы, кэши и результаты временные. GitHub-данные изменчивы; сбои сети/авторизации — SKIP. PASS относится к конкретному случаю, а не всем комбинациям.', '',
       'Запуск: `.venv/bin/python scripts/audit_integrations.py --github` (без флага сетевые проверки SKIP).', '', '| Проверка | Статус | Детали |','|---|---|---|']
for label,status,detail in results:
    detail=detail.replace('|','\\|').replace('\n',' ')[:650]
    lines.append(f'| {label} | {status} | {detail} |')
lines += ['', f'Итого: {len(results)}; PASS {counts["PASS"]}, FAIL {counts["FAIL"]}, SKIP {counts["SKIP"]}.', '', 'Docker daemon и Kubernetes cluster не тестировались; по решению пользователя проверка Kubernetes-кластера не требуется. Полный stdout и stderr доступны через пути row; наличие только stdout во view не означает отсутствие stderr.', '', 'Подготовка использованных инструментов: [отдельная инструкция](14-integration-setup.md).', '']
(ROOT/'benchmark/audits/14-integration-audit.md').write_text('\n'.join(lines))
print(counts)
for label,status,detail in results: print(f'{status} {label}: {str(detail)[:300]}')
sys.exit(1 if counts['FAIL'] else 0)

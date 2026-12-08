# 10. Расширенный аудит реальных вызовов

Команда: `.venv/bin/python scripts/audit_commands.py`. Временный репозиторий и пакет изолированы; сетевые операции не выполняются.
В каждом пункте запущен реальный процесс. PASS у манифеста означает только успех выбранной команды и выбор плагина, не качество view и не все флаги.
Fallback запускается с PATH без rg и настоящим grep. Набор не является исчерпывающим по всем комбинациям, ОС и версиям.

| Раздел | Проверка / манифест | Статус | Детали |
|---|---|---|---|
| exec | E01 stdout dedup сохраняет stderr другого вызова | PASS |  |
| exec | E02 разные id не перезаписывают файлы | PASS |  |
| exec | E03 parallel allowlist не пропускает составную команду | PASS |  |
| exec | E30 dedup не ссылается на перезаписанный id | PASS |  |
| exec | E04 --read файл с пробелом в пути | PASS |  |
| exec | E05 --read без завершающего newline | PASS |  |
| exec | E06 dedup учитывает --filter | PASS |  |
| exec | E07 gain без view | PASS |  |
| exec | E08 --since исключает старые git-коммиты | PASS |  |
| exec | E09 --detail full содержит текст | PASS |  |
| exec | E10 неверный элемент пакета не теряется молча | PASS |  |
| exec | E11 exit 124 не является таймаутом | PASS |  |
| exec | E12 --lossless объявленный в плане | PASS | rc=0 |
| exec | E13 --until на поддерживаемом read | PASS | rc=0 |
| exec | E31 неподдерживаемая дата отклоняет весь batch | PASS |  |
| exec | E32 конфликтующие флаги даты git | PASS |  |
| exec | E33 git status -z и pathspec без подмены | PASS |  |
| exec | E34 git status сохраняет длинный путь | PASS |  |
| exec | E35 git status уважает заданный формат | PASS |  |
| exec | E36 git remote сохраняет длинный URL | PASS |  |
| exec | E37 git log с неявным pathspec сохраняет defaults | PASS |  |
| exec | E38 git add не сообщает успех при ошибке | PASS |  |
| exec | E39 lockfile-сводка сохраняет соседний diff | PASS |  |
| exec | E40 явные форматы git status сохраняют порядок | PASS |  |
| exec | E14 duplicate ID | PASS | rc=2 |
| exec | E15 --expand отсутствует | PASS | rc=2 |
| exec | E16 git log -1 не переопределяется defaults | PASS |  |
| exec | E17 git diff -U4 не переопределяется defaults | PASS |  |
| exec | E26 git diff с путём не ломается rewrite | PASS |  |
| exec | E27 --read сохраняет newline среза | PASS |  |
| exec | E28 --read бинарного файла metadata-only | PASS |  |
| exec | E29 --attr since ограничивает git log | PASS |  |
| exec | E18 error-плагин создаёт sidecar без распознанных строк | PASS |  |
| exec | E19 точные дубли ошибок сохраняют счётчик | PASS |  |
| exec | E20 --raw сохраняет stdout и stderr | PASS |  |
| exec | E21 --input отсутствующий файл | PASS | rc=2 |
| exec | E22 --mode неверный | PASS | rc=2 |
| exec | E23 --timeout неверное число | PASS | rc=2 |
| exec | E24 --expand конфликт с --cmd | PASS | rc=2 |
| exec | E25 lossless конфигурация raw stdout | PASS |  |
| packaging | P01 работа встроенных манифестов без PyYAML | PASS |  |
| packaging | P02 установленный multi-bench | PASS |  |
| fallback | S26 скрытые файлы и явный скрытый root | PASS |  |
| fallback | S27 явно заданный root внутри vendor | PASS |  |
| fallback | S28 exclude имеет приоритет над include | PASS |  |
| fallback | S29 glob исключает каталог, но не явный root | PASS |  |
| fallback | S30 позиционный файл не glob и не поддерево | PASS |  |
| fallback | S31 -r -e не превращает отсутствующий путь в шаблон | PASS |  |
| fallback | S32 smart-case со вторым бескастовым шаблоном | PASS |  |
| fallback | S33 basename include не открывает все скрытые каталоги | PASS |  |
| fallback | S01 простой поиск и двоеточия в тексте | PASS |  |
| fallback | S02 fixed strings | PASS |  |
| fallback | S03 ignore-case | PASS |  |
| fallback | S04 invert | PASS |  |
| fallback | S05 context 1 | PASS |  |
| fallback | S06 smart-case для нескольких паттернов | PASS |  |
| fallback | S07 exclude все файлы | PASS | rc=1 в обоих |
| search | S08 позиционный отсутствующий файл | PASS |  |
| search | S09 недоступный --output без traceback | PASS |  |
| search | S10 отрицательный max-per-file | PASS |  |
| search | S11 нулевой max-total | PASS | rc=0; inline пуст, полные совпадения сохранены обоими backend |
| fallback | S12 исключения vendor совпадают | PASS |  |
| search | S13 -o и Rust Unicode regex | PASS |  |
| search | S14 контекст при соседних совпадениях | PASS |  |
| search | S15 -e и позиционный файл | PASS |  |
| search | S16 -c выдаёт нули для файлов без совпадений | PASS |  |
| search | S17 комбинация -v -o | PASS |  |
| search | S18 -c с расширенным лимитом | PASS |  |
| search | S19 булев --flag=value отклоняется | PASS |  |
| search | S20 --regexp= и позиционный файл | PASS |  |
| fallback | S21 -A1 в fallback | PASS |  |
| search | S25 исключение пользовательского каталога spill | PASS |  |
| search | S22 --recursive с каталогом | PASS |  |
| search | S23 повторяемый --include | PASS |  |
| search | S24 комбинация -c -l | PASS |  |
| hooks | H01 post не исполняет команду повторно | PASS |  |
| hooks | H02 pre fail-open на не-object JSON | PASS |  |
| bench | H03 отсутствующий baseline не игнорируется | PASS |  |
| bench | H04 некорректный объект задачи | PASS |  |
| bench | H07 пробельный факт отклоняется до запуска пакета | PASS |  |
| bench | H08 fact-recall читает sidecar и проверяет целые строки | PASS |  |
| bench | H05 must_preserve учитывает агентский view | PASS |  |
| bench | H06 пустой benchmark не успешен | PASS |  |
| plugins | build/cargo | SKIP | отсутствует локальный исполняемый файл cargo |
| plugins | build/cargo-build | SKIP | отсутствует локальный исполняемый файл cargo |
| plugins | build/curl | PASS | rc=0; plugin=build/curl; view=True; cmd=curl file:///tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | build/docker-build | SKIP | отсутствует исполняемый файл docker |
| plugins | build/npm-i | PASS | rc=0; plugin=build/npm-i; view=True; cmd=npm i --ignore-scripts --offline |
| plugins | build/npm-install | PASS | rc=0; plugin=build/npm-install; view=True; cmd=npm install --ignore-scripts --offline |
| plugins | build/npm-run | PASS | rc=0; plugin=build/npm-run; view=True; cmd=npm run hello |
| plugins | docker/kubectl | SKIP | отсутствует исполняемый файл kubectl |
| plugins | docker/logs | SKIP | отсутствует исполняемый файл docker |
| plugins | docker/ps | SKIP | отсутствует исполняемый файл docker |
| plugins | gh/api | PARTIAL | rc=0; plugin=gh/api; view=False; cmd=gh api --help; только help, не API/установка |
| plugins | gh/pr | PARTIAL | rc=0; plugin=gh/pr; view=True; cmd=gh pr --help; только help, не API/установка |
| plugins | gh/run | PARTIAL | rc=0; plugin=gh/run; view=True; cmd=gh run list --help; только help, не API/установка |
| plugins | gh/run-view | PARTIAL | rc=0; plugin=gh/run-view; view=False; cmd=gh run view --help; только help, не API/установка |
| plugins | git/_parent | N/A | родительский манифест без собственной команды |
| plugins | git/add | PASS | rc=0; plugin=git/add; view=True; cmd=git add tracked.txt |
| plugins | git/blame | PASS | rc=0; plugin=git/blame; view=False; cmd=git blame -L 1,2 -- tracked.txt |
| plugins | git/branch | PASS | rc=0; plugin=git/branch; view=False; cmd=git branch --list |
| plugins | git/commit | PASS | rc=0; plugin=git/commit; view=False; cmd=git commit -m audit-change |
| plugins | git/diff | PASS | rc=0; plugin=git/diff; view=True; cmd=git diff |
| plugins | git/log | PASS | rc=0; plugin=git/log; view=False; cmd=git log --oneline -3 |
| plugins | git/push | PASS | rc=0; plugin=git/push; view=False; cmd=git push /tmp/multi-audit-s8u3_u_9/remote.git HEAD:refs/heads/audit |
| plugins | git/remote | PASS | rc=0; plugin=git/remote; view=False; cmd=git remote -v |
| plugins | git/show | PASS | rc=0; plugin=git/show; view=False; cmd=git show --stat HEAD |
| plugins | git/stash | PASS | rc=0; plugin=git/stash; view=False; cmd=git stash list |
| plugins | git/status | PASS | rc=0; plugin=git/status; view=True; cmd=git status |
| plugins | lint/clippy | SKIP | отсутствует локальный исполняемый файл cargo |
| plugins | lint/eslint | PASS | rc=0; plugin=lint/eslint; view=False; cmd=eslint --no-config-lookup /tmp/multi-audit-s8u3_u_9/clean.js |
| plugins | lint/mypy | PASS | rc=0; plugin=lint/mypy; view=True; cmd=mypy --cache-dir /tmp/multi-audit-s8u3_u_9/mypy-cache /tmp/multi-audit-s8u3_u_9/clean.py |
| plugins | lint/prettier | PASS | rc=0; plugin=lint/prettier; view=True; cmd=prettier --check /tmp/multi-audit-s8u3_u_9/clean.js |
| plugins | lint/ruff | PASS | rc=0; plugin=lint/ruff; view=True; cmd=ruff check /tmp/multi-audit-s8u3_u_9/clean.py |
| plugins | lint/tsc | PASS | rc=0; plugin=lint/tsc; view=False; cmd=tsc --noEmit --skipLibCheck /tmp/multi-audit-s8u3_u_9/clean.ts |
| plugins | pkg/npm-ls | PASS | rc=0; plugin=pkg/npm-ls; view=True; cmd=npm ls --depth=0 |
| plugins | pkg/pip-install | PASS | rc=0; plugin=pkg/pip-install; view=True; cmd=pip install --no-index --no-deps --target /tmp/multi-audit-s8u3_u_9/pip-target /tmp/multi-audit-s8u3_u_9/auditfixture-1.0-py3-none-any.whl |
| plugins | pkg/pip3-install | PASS | rc=0; plugin=pkg/pip3-install; view=True; cmd=pip3 install --no-index --no-deps --target /tmp/multi-audit-s8u3_u_9/pip3-target /tmp/multi-audit-s8u3_u_9/auditfixture-1.0-py3-none-any.whl |
| plugins | read/cat | PASS | rc=0; plugin=read/cat; view=True; cmd=cat /tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | read/head | PASS | rc=0; plugin=read/head; view=False; cmd=head -n 20 /tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | read/nl | PASS | rc=0; plugin=read/nl; view=True; cmd=nl /tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | read/sed | PASS | rc=0; plugin=read/sed; view=False; cmd=sed -n '41,80p' /tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | read/tail | PASS | rc=0; plugin=read/tail; view=False; cmd=tail -n 20 /tmp/multi-audit-s8u3_u_9/many.txt |
| plugins | search/find | PASS | rc=0; plugin=search/find; view=False; cmd=find /tmp/multi-audit-s8u3_u_9/tree -type f |
| plugins | search/grep | PASS | rc=0; plugin=search/grep; view=True; cmd=grep -rn alpha /tmp/multi-audit-s8u3_u_9/tree |
| plugins | search/ls | PASS | rc=0; plugin=search/ls; view=False; cmd=ls -la /tmp/multi-audit-s8u3_u_9/tree |
| plugins | search/rg | PASS | rc=0; plugin=search/rg; view=True; cmd=rg -n alpha /tmp/multi-audit-s8u3_u_9/tree |
| plugins | search/tree | PASS | rc=0; plugin=search/tree; view=False; cmd=tree /tmp/multi-audit-s8u3_u_9/tree |
| plugins | test/cargo-test | SKIP | отсутствует локальный исполняемый файл cargo |
| plugins | test/go-test | SKIP | отсутствует локальный исполняемый файл go |
| plugins | test/jest | PASS | rc=0; plugin=test/jest; view=False; cmd=jest --runInBand --config="{}" --runTestsByPath /tmp/multi-audit-s8u3_u_9/clean.test.js |
| plugins | test/jest-npx | PASS | rc=0; plugin=test/jest-npx; view=False; cmd=npx jest --runInBand --config="{}" --runTestsByPath /tmp/multi-audit-s8u3_u_9/clean.test.js |
| plugins | test/pytest | PASS | rc=0; plugin=test/pytest; view=True; cmd=pytest -q --no-cov /tmp/multi-audit-s8u3_u_9/pass_test.py |
| plugins | test/pytest-module | PASS | rc=0; plugin=test/pytest-module; view=True; cmd=python3 -m pytest -q --no-cov /tmp/multi-audit-s8u3_u_9/pass_test.py |
| error-plugins | cargo-test | SKIP | cargo отсутствует |
| error-plugins | go-test | SKIP | go отсутствует |
| error-plugins | ruff | PASS | rc=1, exit=1, sidecar создан; plugin=lint/ruff |
| error-plugins | mypy | PASS | rc=1, exit=1, sidecar создан; plugin=lint/mypy |
| error-plugins | tsc | PASS | rc=1, exit=1, sidecar создан; plugin=lint/tsc |
| error-plugins | eslint | PASS | rc=1, exit=1, sidecar создан; plugin=lint/eslint |
| error-plugins | pytest | PASS | rc=1, exit=1, sidecar создан; plugin=test/pytest |
| error-plugins | jest | PASS | rc=1, exit=1, sidecar создан; plugin=test/jest |

Итого: 142; PASS 126, FAIL 0, PARTIAL 4, SKIP 11, N/A 1.

PARTIAL — запущена только справка, а не основная функциональность. FAIL — фактические расхождения с проверяемым ожиданием; см. отдельные баг-репорты. SKIP — не проверено.

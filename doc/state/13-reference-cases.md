# 13. Справочник команд и атрибутов multi-cli

Пункты ниже проверяются **реальным subprocess-вызовом** раннером
`scripts/smoke_reference.py` (см. отчёт `../../benchmark/audits/09-reference-report.md`).
Раннер работает в полном режиме (`MULTI_CLI_ROW=full`), поэтому ожидания ниже
описывают полный row; compact-вывод по умолчанию — см.
[11-data-formats.md](11-data-formats.md) §1.0.
Легенда ожидания: `rc` — код возврата процесса, `JSON` — stdout разбирается
как JSON-Lines (строки + `_meta`). Это не исчерпывающая проверка всех комбинаций. Для некоторых пунктов проверяется только код/структура, не качество плагина; отсутствующие внешние утилиты отмечаются SKIP.

**Коды возврата (единые):** `0` — успех/есть совпадения · `1` — провал
(команда упала, таймаут, нет совпадений) · `2` — ошибка аргументов.

---

## A. multi-exec — пакетный запуск

| # | Атрибут / вариация | Реальный вызов | Ожидание |
|---|---|---|---|
| A1 | `--help` | `multi-exec --help` | rc=0, `Usage` |
| A2 | `--cmd` одиночная | `--cmd "id=a2 :: echo refneedle-ok"` | rc=0, JSON, `stdout.path` существует |
| A3 | `--cmd` пакет (multi) | `--cmd "id=a31 :: echo one" --cmd "id=a32 :: echo two"` | rc=0, 2 строки |
| A4 | `--raw` | A2 + `--raw` (уникальный текст) | rc=0, `raw_bypass` в `_meta` |
| A5 | `--detail meta\|preview\|full` | 3 вызова | rc=0 у всех |
| A6 | `--detail` бад | `--detail mega` | rc=2 |
| A7 | `--timeout` | `--cmd "id=a7 :: sleep 5" --timeout 1` | rc=1, `status=timeout` |
| A8 | `--input FILE` | `--input fixtures/in.json` (JSON-массив `{id,cmd}`) | rc=0, строки из файла |
| A9 | `--mode sequential` | `--mode sequential --cmd …` | rc=0 |
| A10 | `--gain` | `--gain --cmd …` | rc=0, `_meta.gain` |
| A11 | `--expand ID` | после A3: `--expand a32` | rc=0, полный stdout |
| A12 | `--filter "\|a\|b"` | `--filter "\|hello\|bye"` на батче | rc=0, `filter` в row |
| A13 | `--since DATE` | `--since 2020-01-01 --cmd …` | rc=0 |
| A14 | `--attr k=v` | `--attr tier=hot --cmd …` | rc=0 |
| A15 | `--symbols FILE` | `--symbols multi_cli/exec.py` | rc=0, JSON-Lines символов |
| A16 | `--symbols` не standalone | `--symbols x --cmd "…"` | rc=2 |
| A17 | `--symbols` нет файла | `--symbols /nope.py` | rc=2 |
| A18 | без аргументов | `multi-exec` | rc=2 |
| A19 | неизвестный флаг | `--bogus` | rc=2, `unknown flag` |
| A20 | пустая команда | `--cmd "id=a20 :: "` | rc=0, пустая команда считается успешно выполненной (открытый вопрос валидации) |
| A21 | `--require` (зависимость выполнена) | `--cmd "id=a211 :: echo ok" --cmd "id=a212 :: echo y" --require "a212=a211"` | rc=0, обе строки `ok` |
| A22 | `--require` (зависимость упала) | `--cmd "id=a221 :: exit 3" --cmd "id=a222 :: echo y" --require "a222=a221"` | rc=1, вторая строка `status=skipped`, `skipped_by=["a221"]`, `_meta.skipped=1` |
| A23 | `--stop-on-error` | `--cmd "id=a231 :: exit 1" --cmd "id=a232 :: echo y" --stop-on-error` | rc=1, вторая строка `skipped_reason=stop_on_error` |
| A24 | `--expect` / `--expect-re` | `--cmd "id=a241 :: echo BUILD_OK" --expect "a241=BUILD_OK"`; `--expect-re "a241=^BUILD"` | rc=0, `status=ok` |
| A25 | `--expect` провал | `--cmd "id=a251 :: echo hello" --expect "a251=nope"` | rc=1, `status=error`, `expect_failed=[{kind:text,expr:nope}]` |
| A26 | гейты: ошибки до запуска | `--require "a26=zzz"`; `--require "a26=a26"`; `--expect-re "a26=("`; `--mode parallel --require …` | rc=2 |

## B. multi-exec — чтение (read)

| # | Атрибут / вариация | Реальный вызов | Ожидание |
|---|---|---|---|
| B1 | `--read FILE` | окно по умолчанию (100) | rc=0, `view` + omitted-метки |
| B2 | `+offset limit` | `--read "FILE +40 20"` | rc=0, `offset=40`, маркер `of N` |
| B3 | за EOF | `--read "FILE +9999 10"` | rc=1, `offset beyond EOF` |
| B4 | нет файла | `--read /nope` | rc=1 |
| B5 | `signatures` | `--read "multi_cli/search.py signatures"` | rc=0, строки `N: def name` |
| B6 | дедуп среза | тот же `+40 20` дважды | rc=0, второй: `read.dup_of` |

## C. multi-search — нативные атрибуты

| # | Атрибут / вариация | Реальный вызов | Ожидание |
|---|---|---|---|
| C1 | `--help` | `multi-search --help` | rc=0, `Usage` |
| C2 | `--root --pattern` (дерево) | поиск `alpha` в фикстуре | rc=0, `_meta.tree` |
| C3 | `--flat` | то же + `--flat` | rc=0, строки `{file,line,match}` |
| C4 | `--pattern` ×2 (OR) | `--pattern alpha --pattern omega` | rc=0, `patterns=2` |
| C5 | `--include` | `--include "*.txt"` | rc=0, только txt |
| C6 | `--max-per-file 1` | | rc=0, ≤1 hit/файл |
| C7 | `--max-total 2` | | rc=0, ≤2 rows (flat) |
| C8 | `--context 1` | | rc=0, `ctx_after/ctx_before` |
| C9 | `--truncate 20` | | rc=0, match ≤20 |
| C10 | `--rank none` | | rc=0, без `score` |
| C11 | `--rank bad` | | rc=2 |
| C12 | `--tokenizer code` | | rc=0 |
| C13 | `--tokenizer bad` | | rc=2 |
| C14 | `--top-score` | | rc=0, `_meta.scores` |
| C15 | `--output FILE` | | rc=0, файл создан |
| C16 | `--results` | поиск по spill прогона | rc=0, `*.stdout` найден |
| C17 | без `--root` | | rc=2 |
| C18 | без `--pattern` | | rc=2 |
| C19 | root не найден | `--root /nope` | rc=2 |
| C20 | `--root .` без include | | rc=2 |
| C21 | нет совпадений | паттерн-мусор | rc=1 |

## D. multi-search — частичная grep-совместимость

Список — поддерживаемые названия, а не полная совместимость. Основной
backend — **Rust regex ripgrep**, fallback — `grep -E`; это разные диалекты,
оба не эквивалентны GNU grep по умолчанию (BRE). Регистр по умолчанию —
smart-case, вывод — JSONL, поиск рекурсивный с исключениями и лимитами.
Контекст в fallback отсутствует. `-h` показывает help, а не скрывает имя файла.

Реально выявленные расхождения: `-o` возвращает только первое вхождение на
строку; `-c` ограничен предварительной выборкой; `-v` может пропустить строки
после лимита; `--` не защищает позиционный шаблон, начинающийся с `-`;
некорректный regex может ошибочно давать rc=1 вместо rc=2. Результат `-o`/`-v`
также зависит от Python regex, который не равен Rust regex. См. X1–X5 в отчёте.

Для точной семантики и флагов используйте настоящий `grep` через `multi-exec`
и читайте файл `stdout.path`: оболочка выдаёт JSONL, а не вывод grep напрямую.

| # | grep-флаг | Реальный вызов | Ожидание |
|---|---|---|---|
| D1 | позиционный паттерн | `multi-search --root T alpha` | rc=0 |
| D2 | паттерн + файл | `multi-search alpha T/a.txt` | rc=0, только a.txt |
| D3 | паттерн + каталог | `multi-search alpha T/sub` | rc=0, только sub/ |
| D4 | `-e P` ×2 | `-e alpha -e omega` | rc=0, OR |
| D5 | `-eP` (приклеен) | `-ealpha` | rc=0 |
| D6 | `-i` | `-i OMEGA` (строчный текст) | rc=0, найдено |
| D7 | `-i` контроль | `OMEGA` без `-i` | rc=1 (регистр) |
| D8 | `-w` | `-w alp` (в тексте `alpha`) | rc=1, `-w alpha` → rc=0 |
| D9 | `-F` | `-F "a.pha"` (только литерал) | rc=0 |
| D10 | `-x` | `-x "whole line here"` | rc=0, только целая строка |
| D11 | `-n` (no-op) | `-n alpha` | rc=0, как C2 |
| D12 | `-H` (no-op) | `-H alpha` | rc=0 |
| D13 | `-c` | `-c alpha` | rc=0, `{file,count}` |
| D14 | `-l` | `-l alpha` | rc=0, `{file}` |
| D15 | `-o` | `-o alp` | rc=0, `match="alp"` |
| D16 | `-v` | `-v alpha` | rc=0, строки без alpha |
| D17 | `-A1 -B1` | | rc=0, оба ctx-поля |
| D18 | `-C2` | | rc=0, ctx обе стороны |
| D19 | `-r` (+cwd) | `-r alpha` (chdir в фикстуру) | rc=0 |
| D20 | `-r` + каталог | `-r alpha T/sub` | rc=0, только sub |
| D21 | `--exclude` | `--exclude sub alpha` | rc=0, без sub |
| D22 | `--exclude=G` | `--exclude=*.bin` | rc=0 |
| D23 | кластер `-iw` | `-iw OMEGA` | rc=0 |
| D24 | `--regexp=` | `--regexp=alpha` | rc=0 |
| D25 | `--` | `-- alpha` | rc=0 |
| D26 | `-h` (help) | `-h` | rc=0, Usage |
| D27 | неизвестный `-z` | | rc=2 |
| D28 | `-e` без значения | | rc=2 |
| D29 | битый `--rank`/`--context` | `--context abc` | rc=2 |
| D30 | значение с `-` | `--pattern -x` | rc=1 (паттерн принят) |
| D31 | smart-case | `alpha` матчит `ALPHA` (строчный паттерн) | rc=0 |
| D32 | отсутствие паттерна-мусора | `zzz-no-hit` | rc=1 |

## E. Реальные команды плагинов (через multi-exec)

| # | Команда (реальный запуск) | Манифест | Ожидание |
|---|---|---|---|
| E1 | `git status` | git/status | rc=0, view-группировка XY |
| E2 | `git log --oneline -5` | git/log | rc=0, строки коммитов |
| E3 | `git diff --stat` | git/diff | rc=0 |
| E4 | `git branch --list` | git/branch | rc=0 |
| E5 | `git stash list` | git/stash | rc=0 |
| E6 | `git remote -v` | git/remote | rc=0 |
| E7 | `git blame -L 1,2 -- multi_cli/cli.py` | git/blame | rc=0 |
| E8 | `ls -la` (фикстура) | search/ls-la | rc=0, counts + компактный список |
| E9 | `cat` длинного файла (300 строк) | read/cat | rc=0, окно + omitted |
| E10 | `head -n 20` / `tail -n 20` | read/head, tail | rc=0 |
| E11 | `wc -l file` | generic | rc=0 |
| E12 | `find . -name "*.txt"` | search/find | rc=0 |
| E13 | `grep -rn "alpha" фикстура` (настоящий grep) | search/grep | rc=0 |
| E14 | `rg "alpha" фикстура` (настоящий rg) | search/rg | rc=0 |
| E15 | `python -m pytest tests/test_config.py -q` | test/pytest | rc=0, failed=0 |
| E16 | `python -m pytest tests/test_config.py -q -k nohit` (нет тестов) | test/pytest | rc≠0, ошибка в errors |
| E17 | `npm --version` | generic/build | rc=0 |
| E18 | `npm ls --depth=0` (нет package.json) | pkg/npm-ls | rc зависит от npm/окружения (в пустом каталоге здесь rc=0) |
| E19 | `gh --version` | generic | rc=0 |
| E20 | `curl --version` | build/curl | rc=0 |
| E21 | `pip3 --version` | generic | rc=0 |
| E22 | `cargo test` (нет туза) | build/cargo-test | SKIP, если утилита отсутствует; плагин на реальном инструменте не проверен |
| E23 | `docker ps` (нет туза) | docker/ps | SKIP, если утилита отсутствует; плагин на реальном инструменте не проверен |
| E24 | `kubectl get pods` (нет туза) | docker/kubectl | SKIP, если утилита отсутствует; плагин на реальном инструменте не проверен |
| E25 | `ruff check clean.py` (локальная фикстура) | lint/ruff | rc=0 при установленной утилите; иначе SKIP |
| E26 | `mypy clean.py` (локальная фикстура) | lint/mypy | rc=0 при установленной утилите; иначе SKIP |

## F. multi-bench и хуки

| # | Что | Реальный вызов | Ожидание |
|---|---|---|---|
| F1 | bench --help | `multi-bench --help` | rc=0, `must_preserve` |
| F2 | bench ≥10 задач | `multi-bench benchmark/bench-tasks-sample.json` | rc=0, `passed==tasks≥10` |
| F3 | bench + baseline | `… --baseline benchmark/bench-baseline-sample.json` | rc=0, `delta_pct` |
| F4 | bench bad file | `multi-bench /nope.json` | rc=2 |
| F5 | hooks выключены | `hooks post` без env | rc=0, пустой stdout |
| F6 | hooks включены | `MULTI_CLI_HOOKS=1 hooks post` (git status и готовый tool_response) | rc=0, summary JSON без повторного запуска |
| F7 | hooks нет.stdin-JSON | `MULTI_CLI_HOOKS=1 hooks post <<< "{broken"` | rc=0 |
| F8 | hooks usage | `hooks` без аргументов | rc=2 |

## G. Страховки на реальных вызовах

| # | Что | Реальный вызов | Ожидание |
|---|---|---|---|
| G1 | дедуп stdout | одна и та же команда дважды | второй: `stdout.dup_of`, `path=null` |
| G2 | ratio/мини-вывод | `echo hi` | rc=0, корректный статус |
| G3 | секреты | `echo api_key=SECRET…` (тестовый маркер) | ожидается маскирование; сейчас FAIL: protected сохраняет секрет и raw содержит секрет |
| G4 | `--gain` агрегат | батч + `--gain` | rc=0, `_meta.gain` (цена только при заданном тарифе) |
| G5 | ошибки → sidecar | заведомо падающая команда | `<id>.errors` создан |
| G6 | denylist pre | `--cmd "git status | cat"` (pipe) | rc=0, rewrite пропущен, команда не меняется |

---

*Отчёт реального прогона: [09-reference-report.md](../../benchmark/audits/09-reference-report.md) ·
запуск: `python3 scripts/smoke_reference.py` · реализация флагов:
`multi_cli/search.py` (grep-совместимость), `multi_cli/exec.py`.*

## H. Дополнительные проверки

Пункты X1–X5 сравнивают семантику с системным GNU grep; X6–X19
проверяют parallel, `--json` и длинные формы grep-флагов. Результаты и
известные несоответствия — в [отчёте](../../benchmark/audits/09-reference-report.md).

Дополнительный аудит всех манифестов: [10-command-audit.md](../../benchmark/audits/10-command-audit.md); отдельные [баг-репорты](../bugreports/README.md).

Дифференциальная проверка 128 сочетаний grep-флагов на rg и fallback: [13-grep-matrix.md](../../benchmark/audits/13-grep-matrix.md).

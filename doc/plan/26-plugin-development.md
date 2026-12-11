# 26. Разработка плагинов по реальной истории Kilo (все проекты)

**Статус:** НЕ НАЧАТ · **Дата:** 2026-12-11 · **Источник:**
`benchmark/kilo-history-stats.json` (47 869 вызовов, 701 семейство,
41 222 уникальных команды, 19 064 набора аргументов, 28 381 705 токенов),
`benchmark/kilo-command-coverage.md` · **Зависимости:** [20](20-plugin-tools.md),
[21](21-plugin-implementation.md), [22](22-plugin-hardening.md) (контракт
6.17–6.37), [25](25-full-read-reduction.md).

Сессии в статистике — старые: команды шли напрямую, минуя multi-cli. Поэтому
план строится по двум направлениям: (а) плагины должны уметь обрабатывать
команды **в обёртках** (`cd … && …`, `env`, `timeout`, `bash -c`), иначе
38.5% объёма не матчится; (б) плагины должны закрывать **аргументы**, которые
агенты реально используют, а не только `argv_prefix`.

## 1. Что показала история

| Семейство | Вызовов | Уник. команд | Уник. атр. наборов | Токены | Доля |
|---|---:|---:|---:|---:|---:|
| `cd` (обёртки) | 15 771 | 14 072 | 5 961 | 9 022 002 | 31.8% |
| `sed` | 4 130 | 3 766 | 368 | 4 571 625 | 16.1% |
| `grep` | 5 184 | 4 762 | 1 800 | 2 749 975 | 9.7% |
| `rg` | 2 039 | 1 880 | 799 | 1 503 081 | 5.3% |
| `multi-exec.sh` | 595 | 565 | 78 | 1 153 178 | 4.1% |
| `ls` | 2 831 | 2 491 | 1 357 | 1 006 768 | 3.5% |
| `cat` | 823 | 750 | 253 | 901 409 | 3.2% |
| `git diff` | 652 | 463 | 205 | 801 260 | 2.8% |
| `git show` | 629 | 482 | 227 | 620 320 | 2.2% |
| `echo` | 631 | 584 | 486 | 401 742 | 1.4% |
| `git log` | 517 | 464 | 384 | 282 952 | 1.0% |
| `find` | 536 | 478 | 364 | 238 260 | 0.8% |

Покрытие: **48.9%** токенов уже закрыто встроенными плагинами, **38.5%** —
обёртки `cd … && …`, **12.6%** — не покрыто.

## 2. Аргументы, которые агенты реально используют

### 2.1. Чтение и поиск

| Семейство | Наборы аргументов (вызовов) | Пример |
|---|---|---|
| `sed` | `-n` (3 265), `---; -n` (160), `-40 -n` (37), `-30 -n` (33), `-20 -n` (49) | `sed -n '1,200p' .doc/harnes/doc_rules.md` |
| `grep` | `-n` (679), `-A -n` (155), `-60 -n` (89), `-40 -n` (161), `--include -40 -rn -v` (20) | `grep -n 'tryComplete…' -A 90 lib/Objects/Order/OrderService.php` |
| `rg` | `-n` (176), `-40 -n` (99), `-30 -n` (98), `-20 -n` (105), `-40; -n` (24) | `rg -n -i 'swap|vhdx|%TEMP%' .doc/architecture/local-dev-resources.md` |
| `ls` | `-la` (544), `-n` (64), `-la -n` (23), `[]` (140), `---; -la` (44) | `ls -la /home/newuser/projects/copytrust/testdeploydocker/.doc/` |
| `cat` | `[]` (323), `-n` (70), `---; -n` (19), `-120` (7), `-60` (18) | `cat .agents/skills/harness-router/children/add-skill/SKILL.md` |
| `find` | `-type` (10), `-name -type` (28), `-name` (16), `-maxdepth -type` (8) | `find . -name "*Zone.Identifier*" -type f` |
| `wc` | `-l` (113), `-l -n` (36), `---; -l -n` (14) | `wc -l .doc/harnes/doc_rules.md` |

### 2.2. Git

| Семейство | Наборы аргументов (вызовов) | Пример |
|---|---|---|
| `git diff` | `--` (124), `-- --unified` (11), `[]` (25), `-- -n` (16), `-- -U3` (3) | `git diff HEAD --unified=0 -- lib/Objects/Cron/Cron.php …` |
| `git show` | `[]` (35), `-n` (126), `--` (24), `-ba` (22), `-ba -n` (31) | `git show releases/5.7.4:sql/migrations/Version20260924150000.php` |
| `git log` | `--date --format -L` (12), `--all --no-walk --oneline --stat` (2), `--oneline` (8) | `git log -L 271,374:lib/Objects/Register/TaskFinishStrategy.php …` |
| `git grep` | `-- -nE` (37), `-- -E -n` (56), `-- -40 -n` (10) | `git grep -nE 'fillProlongationParams|function apply|rollback\(' 9e438676 -- …` |
| `git ls-files` | — (61 вызов, 10 202 токена) | `git ls-files` |

### 2.3. Тесты и сборка

| Семейство | Наборы аргументов (вызовов) | Пример |
|---|---|---|
| `python3 -m unittest` | `-m -s -v` (60), `-m -p -s -v` (35), `-q -s` (16) | `python3 -m unittest discover -s .agents/skills/business-analyst/tests -v` |
| `node --test` | `--test --test-concurrency --test-reporter` (18), `--test --test-concurrency` (15), `--test-name-pattern` (18) | `node --test --test-concurrency=1 --test-reporter=dot fw/tests/js/…` |
| `php` | `-c -d` (8), `--core --fail-on-empty-test-suite --filter -d` (34), `--error-format -c -d` (3) | `php -d short_open_tag=0 tools/phpunit.php --core --filter '…'` |
| `docker exec` | `-lc` (158), `-c` (81), `-80 -i -lc` (2), `-n` (14) | `docker exec copytrust-dev-php-apache-1 sh -lc '…'` |
| `docker compose` | `up -d` и др. (53 вызова, 43 245 токенов) | `docker compose up -d` |
| `ps` | `--sort -eo` (4), `-eo` (4), `--cols --sort -eo` (2) | `ps -eo pid,ppid,stat,comm,%cpu,%mem,wchan:25,args --sort=-%cpu` |

### 2.4. Что внутри обёрток `cd … && …`

| Внутренняя команда | Вызовов | Токенов |
|---|---:|---:|
| `sed` | 2 478 | 2 392 573 |
| `cd` (вложенные) | 4 048 | 2 377 849 |
| `grep` | 2 124 | 1 025 271 |
| `rg` | 782 | 443 470 |
| `python3` | 767 | 190 218 |
| `git` | 724 | 227 599 |
| `ls` | 722 | 257 697 |
| `echo` | 551 | 248 942 |
| `timeout` | 509 | 196 509 |
| `docker` | 345 | 117 014 |
| `cat` | 334 | 355 127 |
| `for` | 316 | 295 225 |
| `php` | 269 | 76 705 |
| `python3 -m unittest` | 138 | 64 064 |

Вывод: внутри обёрток — те же `sed`/`grep`/`rg`/`python3`/`git`/`ls`, для
которых плагины уже есть. Проблема не в отсутствии плагинов, а в том, что
`cd … && …` не матчится по `argv_prefix`.

## 3. Пробелы в существующих плагинах (по аргументам)

| Плагин | Что реально используют | Что делает сейчас | Что добавить |
|---|---|---|---|
| `read/sed` | `-n 'A,Bp'`, цепочки `---;`, окна `-20/-30/-40` | `truncate_lines(300)`, hint | `answers: inventory`: границы окна, число строк, omitted, следующее окно |
| `search/grep` | `-n`, `-A/-B/-C`, `--include`, `-rn`, `-v`, `-E`, head-лимиты | группы + `truncate_lines(300)` | `answers: inventory`: файлы, счётчики, контекст `-A/-B/-C`, «больше нет» |
| `search/rg` | `-n`, `--glob`, `-l`, `-g`, head-лимиты | группы + `truncate_lines(300)` | `answers: inventory`: файлы/счётчики, glob-фильтры |
| `read/cat` | `[]`, `-n`, `-120/-60` | окно 100+20 | `answers: inventory`: диапазон, число строк, следующее окно |
| `read/head` / `read/tail` | `-N` | окно 100 / хвост | `answers: inventory`: границы и направление |
| `search/find` | `-name`, `-type`, `-maxdepth` | preview 120+30 | `answers: inventory`: счётчики по типам, топ путей |
| `search/ls` | `-la`, `-l`, `[]` | preview 120+30 | `answers: inventory`: dirs/files/links/hidden/bytes (как `ls-la`) |
| `git/diff` | `--stat`, `--check`, `-U0`, `-- <paths>` | `change_set`, удаление `index …` | ответы под `--stat`/`--check`/`-U0` |
| `git/show` | `<rev>:<path>`, `--`, `-ba` | `history` | ответ «файл на ревизии»: окно/диапазон, а не история |
| `git/log` | `-L A,B:file`, `--oneline`, `--stat` | `history`, дефолт `-n 10` | ответ `-L` (история строк), `--stat` |

## 4. План разработки

### P0. Wrapper-aware dispatch (движок, не плагин)

**Зачем:** 31.8% токенов — `cd … && …`; внутри — существующие плагины.
Без разворачивания обёрток они не матчатся, даже если агент пустит команду
через multi-exec.

- **P0.1.** `_dispatch.py`: `unwrap_wrappers(tokens)` для `cd <dir> &&`,
  `env A=B …`, `timeout N …`, `nohup`, `nice`, `bash -c '…'`, `sh -lc '…'`,
  `exec`. Возвращает `(argv, cwd, env)`; исходная команда сохраняется для
  `row.cmd`.
- **P0.2.** `_pyplugin.match` использует развёрнутый `argv`; `_engine`
  исполняет с сохранённым `cwd`/`env` (не теряет рабочую папку).
- **P0.3.** Тесты на все обёртки + golden; поведение без обёрток не меняется.

**Критерий:** `cd X && sed -n '1,10p' f` → `read/sed`; `cd X && grep -n p f` →
`search/grep`; `cd X && git status` → `git/status`; покрытие 100%;
`audit_sufficiency --strict` = 0.

### P1. Generic-ответы для проектных скриптов

**Зачем:** `python3 <script>` — 2 612 вызовов / 1 071 148 токенов (3.77%);
проектные `.sh` — 592 / 361 554 (1.27%); `pwsh`/`powershell -File` —
547 / 199 185 (0.70%); `php` — 480 / 178 989 (0.63%). Делать плагин на каждый
скрипт нельзя (D10) — нужен один generic-ответ.

- **P1.1.** `script/python-file` (`python3 <script>`, `.venv/bin/python <script>`):
  `answers: verdict_failures` — exit, длительность, stderr tail, ключевые
  строки, «где смотреть»; без полного stdout.
- **P1.2.** `script/shell-file` (`bash|sh <script>.sh`): тот же контракт.
- **P1.3.** `script/powershell-file` (`pwsh|powershell -NoProfile … -File <script>`):
  тот же контракт, аргументы `-Action/-TaskNumber/...` → `attrs`.
- **P1.4.** `php`: сначала реализовать кандидатов `lint/phpstan` и
  `test/phpunit` (tier-b), затем generic `php` для `tools/phpunit.php`,
  `bin/debug.php`, `codecept`.

**Критерий:** `audit_sufficiency --strict` = 0; golden ≥4 форм; на новом окне
`F` для этих классов ↓; доля полных чтений их вывода ↓.

### P2. Точечные плагины по объёму

| Плагин | `argv_prefix` | Доказательство | Ответ |
|---|---|---|---|
| `test/unittest` | `python -m unittest`, `python3 -m unittest` | 253 вызова / 165 736 (0.58%) | `verdict_failures` |
| `git/grep` | `git grep` | 235 / 163 960 (0.58%) | `inventory` |
| `docker/exec` | `docker exec` | 790 / 165 450 (0.58%) | `verdict_failures` |
| `read/wc` | `wc` | 272 / 159 001 (0.56%) | `inventory` |
| `test/node-test` | `node --test` | 87 / 84 804 (0.30%) | `verdict_failures` |
| `sys/ps` | `ps` | 83 / 91 062 (0.32%) | `inventory` |
| `docker/compose` | `docker compose` | 53 / 43 245 (0.15%) | `verdict_failures` |
| `sys/diff` | `diff` | 28 / 40 944 (0.14%) | `change_set` |
| `git/ls-files` | `git ls-files` | 61 / 10 202 (0.04%) | `ref_list` |

Порядок внутри P2 — по токенам; `test/unittest` и `git/grep` уже есть в
реестре как tier-a/b, их реализация дешевле новых семей.

### P3. Апгрейд read/search-плагинов до `answers`

Для `read/sed`, `search/grep`, `search/rg`, `read/cat`, `read/head`,
`read/tail`, `search/find`, `search/ls`, `git/diff`, `git/show`, `git/log`:
добавить `answers` по таблице §3. Приоритет — по токенам: `sed` (16.1%),
`grep` (9.7%), `rg` (5.3%), `cat` (3.2%), `ls` (3.5%), `git diff` (2.8%),
`git show` (2.2%).

**Критерий:** для каждого плагина — golden ≥4 форм, `audit_sufficiency
--strict` = 0, ответ достаточен без чтения `stdout.path` (6.20).

### P4. Замер после внедрения

- Повторить `kilo_history_stats.py` и `multicli_usage_report.py` на новом
  окне после P0–P3.
- Сравнить: доля токенов, матчащихся плагином (без обёрток), `F`, `realized`.
- Отчёт обновить в `benchmark/kilo-command-coverage.md`.

## 5. Чего не делать

- **Не делать плагины на `echo`, `cd`, `for`, `rm`, `cp`, `umask`, `sleep`** —
  тривиальный shell, pass-through/generic.
- **Не делать отдельный плагин на каждый проектный скрипт** — только
  generic-ответ (D10).
- **Не ломать byte-for-byte golden**: любое изменение view/hint — новый
  golden явным коммитом.
- **Не ослаблять гейты**: `error_cases ≥ 0`, `audit_plugins --strict`,
  `audit_sufficiency --strict`, coverage 100%.

## 6. Приёмка этапа

1. P0: обёртки `cd/env/timeout/bash -c` матчатся существующими плагинами;
   тесты и golden зелёные.
2. P1: generic-ответ покрывает ≥80% вызовов `python3 <script>` на выборке;
   `audit_sufficiency --strict` = 0.
3. P2: каждый новый плагин — golden ≥4 форм, `audit_plugins --strict` = 0,
   `audit_sufficiency --strict` = 0.
4. P3: у read/search-плагинов есть `answers` под наблюдаемые аргументы;
   ответ достаточен без `stdout.path`.
5. Итог: доля токенов, закрываемых плагинами (без обёрток), выросла;
   `F` и `realized` измерены на новом окне; отчёт обновлён.

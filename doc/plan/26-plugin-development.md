# 26. Разработка плагинов по реальной истории Kilo (все проекты)

**Статус:** НЕ НАЧАТ · **Дата:** 2026-12-11 · **Источник:**
`benchmark/kilo-history-stats.json` (47 869 вызовов, 897 сессий, 701 семейство,
41 222 уникальных команды, 19 064 набора аргументов, 28 381 705 токенов),
`benchmark/kilo-command-coverage.md` · **Зависимости:** [20](20-plugin-tools.md),
[21](21-plugin-implementation.md), [22](22-plugin-hardening.md) (контракт
6.17–6.37), [25](25-full-read-reduction.md).

Сессии в статистике — старые: команды шли напрямую, минуя multi-cli. План
строится по трём осям:

- **вывод команды** — что именно печатает команда, как флаги меняют формат,
  что из этого должен извлечь плагин, какие exit-коды считаются ошибкой;
- **аргументы** — какие наборы флагов агенты реально используют (не только
  `argv_prefix`, но и формы вывода внутри семейства);
- **обёртки** — `cd … && …`, `env`, `timeout`, `bash -c`, которые сейчас не
  матчатся по `argv_prefix` (31.8% токенов).

## 0. Что показала история

### 0.1. Объёмы и форма вывода

| Семейство | Вызовов | Уник. команд | Уник. атр. наборов | Токенов | Доля | p50 | p95 | max | Ошибки | Пустые |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `cd` (обёртки) | 15 771 | 14 072 | 5 961 | 9 022 002 | 31.8% | 257 | 2 064 | 12 876 | 0.3% | 0.3% |
| `sed` | 4 130 | 3 766 | 368 | 4 571 625 | 16.1% | 849 | 2 805 | 12 766 | 0.0% | 0.0% |
| `grep` | 5 184 | 4 762 | 1 800 | 2 749 975 | 9.7% | 275 | 1 727 | 12 824 | 0.4% | 0.4% |
| `rg` | 2 039 | 1 880 | 799 | 1 503 081 | 5.3% | 339 | 2 403 | 12 823 | 0.2% | 0.2% |
| `multi-exec.sh` | 595 | 565 | 78 | 1 153 178 | 4.1% | 411 | 6 445 | 12 749 | 0.3% | 0.3% |
| `ls` | 2 831 | 2 491 | 1 357 | 1 006 768 | 3.5% | 156 | 1 248 | 12 813 | 2.7% | 2.8% |
| `cat` | 823 | 750 | 253 | 901 409 | 3.2% | 673 | 3 777 | 11 750 | 0.1% | 0.1% |
| `git diff` | 652 | 463 | 205 | 801 260 | 2.8% | 307 | 4 701 | 12 830 | 0.6% | 0.6% |
| `git show` | 629 | 482 | 227 | 620 320 | 2.2% | 512 | 3 291 | 12 829 | 0.0% | 0.0% |
| `echo` | 631 | 584 | 486 | 401 742 | 1.4% | 336 | 2 313 | 8 010 | 0.2% | 0.2% |
| `git log` | 517 | 464 | 384 | 282 952 | 1.0% | 229 | 1 761 | 12 827 | 0.0% | 0.0% |
| `find` | 536 | 478 | 364 | 238 260 | 0.8% | 111 | 1 485 | 12 830 | 3.2% | 3.2% |

Покрытие: **48.9%** токенов уже закрыто встроенными плагинами, **38.5%** —
обёртки `cd … && …`, **12.6%** — не покрыто.

Проектные скрипты (не в таблице выше, считались отдельно): `python3 <script>` —
2 612 вызовов / 1 071 148 токенов (3.77%); `.sh` — 592 / 361 554 (1.27%);
`pwsh`+`powershell` — 547 / 199 185 (0.70%); `php` — 480 / 178 989 (0.63%).

Наблюдения по форме вывода:

- `sed`/`cat` — длинные строки (p50 849/673 токенов): это чтение файлов,
  плагин обязан отдавать **окно**, а не полный текст.
- `grep`/`rg` — средние (p50 275/339), p95 1.7–2.4K: списки совпадений,
  группировка по файлам обязательна.
- `git diff`/`git show` — p95 4.7K/3.3K: диффы и файлы на ревизии.
- `ls`/`find` — короткие (p50 156/111), но много вызовов; ошибки 2.7%/3.2%
  (недоступные каталоги) — `handles_failure` обязателен.
- `docker exec`/`php` — p50 71/83: короткие статусы, но p95 до 1.2K.
- `ps` — p50 167, но p95 **8 768**: редкие тяжёлые вызовы с полным `args`.

### 0.2. Что внутри обёрток `cd … && …`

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

**Вывод:** внутри обёрток — те же `sed`/`grep`/`rg`/`python3`/`git`/`ls`,
для которых плагины уже есть. Проблема не в отсутствии плагинов, а в том,
что `cd … && …` не матчится по `argv_prefix`. Поэтому P0 — движок, а не
новые плагины.

## 1. Формат спецификации плагина

Каждый плагин в §4 описан одними и теми же полями, достаточными для
реализации без дополнительных вопросов:

| Поле | Смысл |
|---|---|
| `argv_prefix` | префикс токенов для матчинга (после P0 — по развёрнутому argv) |
| `answers` | тип ответа из существующего словаря: `inventory`, `verdict_failures`, `change_set`, `history`, `ref_list`, `commit_result`, `push_result`, `http_result` |
| `streams` | `stdout` \| `both` — читать ли stderr |
| `handles_failure` | обрабатывать ли не-ok exit как штатный случай (не ронять ответ) |
| `on_empty` | `ok` \| `warn` \| `error` — что делать при пустом выводе |
| **Ответ** | ключи ответа (row + view), достаточные без чтения `stdout.path` |
| **View** | форма компактного представления |
| **Hint** | подсказка агенту (что делать дальше) |
| **Golden** | ≥4 формы: small / large / empty / error / chained |
| **Тесты** | unit + e2e, 100% coverage |
| **Размер** | S (≤0.5 дня) / M (1–2 дня) / L (3–5 дней) |

Новые типы ответов не вводятся (D10): везде переиспользуются существующие.

## 2. Анализ вывода и атрибутов по семействам

### 2.1. `sed` — чтение диапазона

**Формы:** `sed -n 'A,Bp' FILE`, `sed -n 'A,$p'`, `sed -n '/start/,/end/p'`,
`sed -n 'A,Bp;C,Dp'`, цепочки `sed -n …; echo ---; sed -n …`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-n` | подавляет авто-вывод; печатаются только строки, попавшие под `p` | 3 265 |
| `'A,Bp'` | строки с A по B включительно; без номеров строк | 3 265 |
| `'A,$p'` | от A до конца файла | часть |
| `/pat/,/pat/` | диапазон по регуляркам, не по номерам | часть |
| `-E`/`-r` | расширенные регулярки в адресах | часть |
| `-e` | несколько скриптов в одной команде | часть |
| `---;` | цепочка: `sed` + `echo` + следующий `sed` | 160 |
| `-40 -n` / `-30 -n` / `-20 -n` | head-окна, обрезка через `\| head -N` | 37 / 33 / 49 |
| `-i` | in-place (патч, не чтение) — шум, исключить | — |

**Вывод:** только выбранные строки, без имён файлов и номеров (если нет `=`
или внешнего `nl`). Пустой вывод, если диапазон за пределами файла. Ошибка
`sed: can't read FILE: No such file or directory` в stderr, **exit 2**.
Бинарные файлы — без изменений, возможны NUL в строках.

**Что извлекать:** границы запрошенного окна `{start, end}`, число
полученных строк, признак «дошли до EOF» (строк меньше, чем просили),
omitted-маркер, следующее окно. Плагин **не** должен пытаться считать общее
число строк файла — `sed` его не сообщает.

**Edge cases:** `sed -n '1,200p'` на 50-строчном файле → 50 строк (EOF);
диапазон `100,50` → пусто; chained-команда → ответ по каждому окну; очень
длинные строки (>4K) — резать по маркеру; файл без завершающего `\n`.

### 2.2. `grep` — поиск с контекстом

**Формы:** `grep [-n] [-i] [-E] [-r] [-l] [-c] [-A N] [-B N] [-C N]
[--include=GLOB] PATTERN [FILE…]`, `grep -rn PATTERN DIR`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-n` | `FILE:LINE:TEXT` (или `LINE:TEXT` для одного файла) | 679 |
| `-i` | регистронезависимый поиск | часть |
| `-E` | расширенные регулярки | часть |
| `-r`/`-R` | рекурсивно, префикс `PATH:` | 666 (внутри cd) |
| `-l` | только имена файлов с совпадениями | часть |
| `-c` | счётчик совпадений на файл | часть |
| `-A N` | N строк после совпадения, разделитель `--` | 155 |
| `-B N` | N строк до совпадения | часть |
| `-C N` | N строк до и после | часть |
| `--include` | фильтр файлов по glob | 265 (внутри cd) |
| `--exclude` | исключение файлов | часть |
| head-лимиты `-20/-30/-40` | обрезка через `\| head -N` | 204 / 189 / 307 |
| `-v` | инверсия совпадений | часть |

**Вывод:** `PATH:LINE:TEXT` при `-n` и нескольких файлах; `LINE:TEXT` для
одного файла; `PATH:TEXT` без `-n`; контекстные строки — `PATH-LINE-TEXT`,
разделитель `--`. **Exit 0** — есть совпадения, **1** — нет совпадений
(пустой stdout), **2** — ошибка (нет файла, неверный regex) с сообщением в
stderr. Бинарные файлы дают `Binary file PATH matches`.

**Что извлекать:** `{files, matches, per_file: {path: count}, truncated,
context}`; для `-l` — список файлов; для `-c` — счётчики. Ответ должен
показывать, что совпадений нет (exit 1 — **не** ошибка).

**Edge cases:** пустой результат (exit 1) → `on_empty: ok` + «нет
совпадений»; бинарный файл; контекстные разделители; очень длинные строки;
regex-ошибка (exit 2) → `verdict: failed` + причина.

### 2.3. `rg` — поиск

**Формы:** `rg [-n] [-i] [-l] [-c] [-A/-B/-C N] [--glob GLOB] [-g GLOB]
PATTERN [PATH…]`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-n` | `PATH:LINE:TEXT` | 176 |
| `-i` | регистронезависимо | часть |
| `-l` | только файлы | 86 |
| `-c` | счётчики | часть |
| `--glob`/`-g` | фильтр путей, `!` — исключение | 123 / 68 |
| `-A/-B/-C` | контекст | часть |
| head-лимиты `-20/-30/-40` | `\| head -N` | 105 / 98 / 99 |
| `-40; -n` | цепочка | 24 |

**Вывод:** как у `grep`, но цвета (ANSI) включаются при tty; в пайпе — без
цветов. Exit 0/1/2 аналогично `grep`. `--heading` агенты почти не используют.

**Что извлекать:** `{files, matches, per_file, globs, truncated}` — та же
семантика, что у `search/grep`.

**Edge cases:** ANSI-коды (срезать до разбора), бинарные пропускаются по
умолчанию, `.gitignore` уважается (совпадений может не быть там, где `grep`
их находит).

### 2.4. `ls` — листинг

**Формы:** `ls`, `ls -l`, `ls -la`, `ls -1`, `ls -R`, `ls -d`, `ls DIR…`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| (без флагов) | имена, по одному в строке в пайпе | 140 |
| `-l` | длинный формат: права, ссылки, owner, group, размер, дата, имя | 90 |
| `-la` | как `-l`, плюс скрытые и `.`/`..`, строка `total N` | 544 |
| `-n` | как `-l`, но UID/GID вместо имён | 64 |
| `-la -n` | комбинация | 23 |
| `-1` | по одному в строке | часть |
| `-R` | рекурсивно с заголовками каталогов | часть |
| `-d` | сам каталог, а не содержимое | часть |
| `---; -la` | цепочка | 44 |

**Вывод:** `-la` — `total N`, затем строки
`-rw-r--r-- 1 user group 123 Dec 11 08:05 name`; `name -> target` для
ссылок; `crw-rw-rw- … major, minor name` для устройств. Ошибки
`ls: cannot open directory 'X': Permission denied`,
`ls: cannot access 'X': No such file or directory` в stderr, **exit 2**.

**Что извлекать:** `{entries, dirs, files, links, hidden, bytes, blocks,
truncated}` — как в `search/ls-la`; для простого `ls` — только имена и
счётчики.

**Edge cases:** >200 записей (cap + omitted); device-файлы (major, minor не
считать байтами); цветовые ANSI-коды (в пайпе обычно нет); пустой каталог;
`ls` нескольких каталогов — заголовки `DIR:`.

### 2.5. `cat` — чтение файла

**Формы:** `cat FILE`, `cat -n FILE`, `cat FILE1 FILE2`, `cat -`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| (без аргументов) | содержимое как есть | 323 |
| `-n` | номера всех строк (включая пустые), формат `     1\tTEXT` | 70 |
| `-b` | номера только непустых строк | часть |
| `-A`/`-v` | непечатаемые символы | часть |
| `-120`/`-60` | `\| head -N` (не флаг cat) | 7 / 18 |
| `---; -n` | цепочка | 19 |

**Вывод:** содержимое файла без изменений; `-n` добавляет номера с
табуляцией (ширина — 6 знаков, затем TAB); несколько файлов склеиваются без
разделителя. Ошибка `cat: FILE: No such file or directory`, **exit 1**.

**Что извлекать:** `{lines, first_lines, last_lines, truncated, next_window}`;
для `-n` — сохранить нумерацию.

**Edge cases:** бинарный файл (не резать по строкам), очень длинные строки,
файл без завершающего перевода строки, несколько файлов.

### 2.6. `head` / `tail` — окна

**Формы:** `head -n N FILE`, `head -N FILE`, `tail -n N FILE`, `tail -N FILE`,
`tail -n +N FILE`, `tail -f` (следование — шум).

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-n N` | первые/последние N строк | 188 / 81 |
| `-N` | то же | часть |
| `-n +N` | с N-й строки до конца | часть |
| `-f` | следование (не reading) — исключить | часть |

**Вывод:** первые/последние N строк; для `tail -n +N` — от N до конца.
Ошибка в stderr, **exit 1**.

**Что извлекать:** `{direction: head|tail, lines, range}`; view — окно.

### 2.7. `find` — поиск файлов

**Формы:** `find [PATH…] [-name P] [-type f|d] [-maxdepth N] [-not -path P]
[-exec …]`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-name` | имя по glob | 28 (+16 только `-name`) |
| `-type f\|d` | тип | 10 |
| `-maxdepth N` | глубина | 8 |
| `-not -path` | исключение путей | часть |
| `-exec` | выполнить команду (шум для чтения) | часть |
| (без фильтров) | все пути | часть |

**Вывод:** по одному пути в строке; ошибки
`find: 'X': Permission denied` в stderr; **exit 0**, если все пути обработаны
(даже с ошибками доступа), **1** — если были ошибки.

**Что извлекать:** `{total, files, dirs, by_ext?, truncated, top_paths}`;
cap 200 + omitted.

**Edge cases:** permission denied (не считать пустым результатом), `-exec`
(не парсить как пути), огромные деревья, пути с пробелами (одна строка —
один путь).

### 2.8. `wc` — счётчики

**Формы:** `wc -l FILE…`, `wc -l`, `wc -c`, `wc -w`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-l` | только строки: `N FILE` | 113 |
| `-l -n` | цепочка `\| sed -n` | 36 |
| `---; -l -n` | цепочка | 14 |
| `-c` | байты | часть |
| `-w` | слова | часть |

**Вывод:** `LINES WORDS BYTES FILE` (или `LINES FILE` с `-l`); для stdin —
без имени. Ошибка `wc: FILE: No such file or directory`, **exit 1**.

**Что извлекать:** `{files: [{path, lines, words, bytes}], total_lines}`.

### 2.9. `git diff` — изменения

**Формы:** `git diff`, `git diff --stat`, `git diff --check`,
`git diff -U0`, `git diff --unified=N`, `git diff -- PATHS`,
`git diff A..B`, `git diff --cached`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `--` | разделитель путей | 124 |
| `--stat` | `FILE \| N +++---` + summary | 107 (внутри cd) |
| `--check` | только ошибки whitespace | 52 |
| `-- --unified=0` | без контекста | 11 |
| `-- -U3` | 3 строки контекста | 3 |
| `--cached` | индекс против HEAD | часть |
| `A..B` | диапазон коммитов | часть |

**Вывод:** `diff --git a/X b/X`, `index …`, `--- a/X`, `+++ b/X`,
`@@ -A,B +C,D @@`, строки `+`/`-`/` `/`\ No newline at end of file`.
`--stat` — `FILE | N +++---` и `N files changed, …`. `--check` —
`FILE:LINE: trailing whitespace.`; **exit 1**, если найдены проблемы,
иначе 0. Обычный `git diff` — exit 0 даже при наличии изменений (если нет
`--exit-code`).

**Что извлекать:** `change_set` `{files, insertions, deletions, hunks,
binary, renames, lockfile}`; для `--stat` — статистику; для `--check` —
список ошибок whitespace.

**Edge cases:** бинарные файлы (`Binary files … differ`), переименования,
смена режима, lockfile-блоки, огромные диффы (p95 4.7K).

### 2.10. `git show` — ревизия/файл

**Формы:** `git show REV:PATH`, `git show REV -- PATHS`, `git show REV`,
`git show --stat REV`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `REV:PATH` | содержимое файла на ревизии | 35 |
| `--` | пути | 24 |
| `-ba` | `nl -ba` после show (номера строк) | 22 |
| `-ba -n` | комбинация | 31 |
| `-n` | `nl -ba` в цепочке | 126 |
| (без аргументов) | HEAD commit: header + patch | часть |

**Вывод:** для `REV:PATH` — файл целиком; для коммита —
`commit HASH`, `Author:`, `Date:`, сообщение, затем patch; `--stat` —
статистика. Ошибка `fatal: invalid object name`, **exit 128**.

**Что извлекать:** для `REV:PATH` — окно файла (не история!); для коммита —
`history` `{hash, author, date, subject, files}`; `--stat` — статистику.

**Edge cases:** бинарный файл, отсутствие ревизии/пути, большой файл
(p95 3.3K), `| sed -n` в цепочке.

### 2.11. `git log` — история

**Формы:** `git log`, `--oneline`, `-n N`, `--stat`, `-L A,B:FILE`,
`--format=…`, `--graph`, `A..B`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `--oneline` | `HASH SUBJECT` | 8 |
| `-n N` | последние N | часть |
| `--stat` | файлы в каждом коммите | 2 |
| `-L A,B:FILE` | история строк файла | 12 |
| `--format` | свой формат | часть |
| `--graph` | ASCII-граф | часть |
| `A..B` | диапазон | часть |

**Вывод:** `commit HASH`, `Author:`, `Date:`, сообщение; `--oneline` —
одна строка на коммит; `-L` — коммиты с диффами по строкам. Пейджер
отключается `GIT_PAGER=cat` (уже есть в плагине).

**Что извлекать:** `history` `{commits, authors, range, files}`; для `-L` —
историю строк с диффами.

### 2.12. `git grep` и `git ls-files`

| Команда | Вывод | Exit | Что извлекать |
|---|---|---:|---|
| `git grep -n [-E] [-i] [-o] PAT [REV] [-- PATHS]` | `PATH:LINE:TEXT` | 0/1 | `inventory` `{files, matches, per_file}` |
| `git ls-files [--modified\|--others\|--stage]` | пути по одному | 0 | `ref_list` `{files, count}` |

Аргументы `git grep`: `-- -nE` (37), `-- -E -n` (56), `-- -40 -n` (10).
Аргументы `git ls-files`: без фильтров (61 вызов / 10 202 токена).

### 2.13. Тесты: `unittest` и `node --test`

**`python3 -m unittest discover -s DIR -p 'test_*.py' -v`** (60 вызовов),
`-m -p -s -v` (35), `-q -s` (16). Вывод:
`test_name (module.Class.test) … ok` или `FAIL`/`ERROR`, затем
`Ran N tests in X.XXXs` и `OK` / `FAILED (failures=N, errors=N)`;
**exit 0/1**. Ошибки импорта/обнаружения — в stderr, exit 1.

**`node --test --test-concurrency=1 --test-reporter=dot|spec|tap FILES…`**
(87 вызовов). Вывод TAP/spec/dot: `TAP version 13`, `ok N - name`,
`duration_ms`, план `1..N`, summary `# tests N`, `# pass N`, `# fail N`,
`# duration_ms …`; **exit 0/1**.

**Что извлекать:** `verdict_failures` `{ran, passed, failed, errors, skipped,
duration, failed_tests, tracebacks_tail}`.

### 2.14. `php` — PHP-инструменты

| Форма | Вывод | Exit |
|---|---|---:|
| `php -d key=val script.php args` | stdout/stderr скрипта | код скрипта |
| `php vendor/bin/phpstan analyse -c phpstan.neon …` | таблица ошибок `LINE  error  message` + summary | 0/1 |
| `php tools/phpunit.php --core --filter '…'` | PHPUnit: `OK (N tests, M assertions)` / `FAILURES!` | 0/1 |
| `php vendor/bin/codecept run …` | Codeception: `OK`/`FAIL` | 0/1 |
| `php bin/debug.php …` | произвольный вывод | код скрипта |

Аргументы: `-c -d` (8), `--core --fail-on-empty-test-suite --filter -d` (34),
`--error-format -c -d` (3).

**Что извлекать:** `verdict_failures` для phpstan/phpunit/codecept;
generic — для остальных.

### 2.15. `docker exec` и `docker compose`

| Команда | Вывод | Exit | Что извлекать |
|---|---|---:|---|
| `docker exec [-i] CONTAINER sh -lc '…'` | stdout/stderr внутренней команды | код внутренней команды | `verdict_failures` `{exit, stderr_tail, stdout_tail}` |
| `docker compose up -d` | `Container … Started` / `Running` / `Healthy` | 0/1 | `verdict_failures` `{services, started, failed}` |
| `docker compose ps` | таблица контейнеров | 0 | `inventory` `{containers, states}` |
| `docker compose logs` | логи сервисов | 0 | `inventory`/preview |

Аргументы `docker exec`: `sh -lc '…'` (158), `sh -c '…'` (81), `-i -lc` (2),
`-n` (14). `docker compose` — 53 вызова / 43 245 токенов, чаще `up -d`.

### 2.16. `ps` — процессы

**Формы:** `ps -eo pid,ppid,stat,comm,%cpu,%mem,args --sort=-%cpu`, `ps aux`.

**Вывод:** заголовок `PID COMMAND …`, затем строки; в пайпе — без цветов.
**Exit 0**. Аргументы: `--sort -eo` (4), `-eo` (4), `--cols --sort -eo` (2).

**Что извлекать:** `inventory` `{processes, count, top_cpu, top_mem,
headers}`; cap 50 строк.

### 2.17. `pwsh` / `powershell` — проектные скрипты

**Формы:** `pwsh -NoProfile -ExecutionPolicy Bypass -File script.ps1
-Action … -TaskNumber …`, `powershell -NoProfile … -File …`.

**Вывод:** stdout/stderr скрипта (часто JSON или таблицы), **exit** код
скрипта. Ошибки PowerShell — в stderr.

**Что извлекать:** generic `verdict_failures` `{exit, duration, stderr_tail,
key_lines}`; аргументы `-Action/-TaskNumber/...` → `attrs`.

### 2.18. `python3 <script>` и `.sh` — проектные скрипты

**Формы:** `python3 script.py args`, `python3 -m module`,
`.venv/bin/python script.py`, `bash script.sh`, `sh -lc '…'`, `./script.sh`.

**Вывод:** произвольный stdout/stderr; **exit** код. Ошибки — в stderr.

**Что извлекать:** generic `verdict_failures` `{exit, duration, stderr_tail,
key_lines}`; для `--help` — секции help.

### 2.19. Обёртки `cd` / `env` / `timeout` / `bash -c`

| Обёртка | Пример | Что делает с выводом |
|---|---|---|
| `cd DIR && CMD` | `cd proj && sed -n '1,200p' file` | меняет cwd, вывод CMD |
| `env A=B CMD` | `PYTHONDONTWRITEBYTECODE=1 python3 …` | задаёт env, вывод CMD |
| `timeout N CMD` | `timeout 180 python3 check.py` | вывод CMD, exit 124 при таймауте |
| `bash -c '…'` / `sh -lc '…'` | `sh -lc 'grep …'` | вывод внутренней команды |
| `nohup`/`nice` | `nohup CMD` | вывод CMD |

**Проблема:** `_dispatch.tokenize` видит `['cd', 'proj', '&&', 'sed', …]` и
не матчит `read/sed`. P0 (§4.0) разворачивает обёртки до матчинга.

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

## 4. Спецификации плагинов

### 4.0. P0 — wrapper-aware dispatch (движок, не плагин)

**Файлы:** `multi_cli/plugins/_dispatch.py`, `_pyplugin.py`, `_engine.py`.

**Зачем:** 31.8% токенов — `cd … && …`; внутри — существующие плагины. Без
разворачивания обёрток они не матчатся, даже если агент пустит команду через
multi-exec.

**Алгоритм:**

1. `unwrap_wrappers(tokens) -> (argv, cwd, env, timeout)`:
   - `cd DIR && …` → `cwd=DIR`, продолжить с остатка;
   - `env A=B … CMD` → `env[A]=B`, продолжить;
   - `timeout N CMD` → `timeout=N`, продолжить;
   - `bash -c '…'` / `sh -lc '…'` → токенизировать внутреннюю строку;
   - `nohup`/`nice`/`exec` → снять.
2. `match(argv)` использует развёрнутый `argv`; `row.cmd` сохраняет исходную
   команду; `row.argv` — развёрнутый.
3. `_engine` исполняет команду с `cwd`/`env`/`timeout` (не терять рабочую
   папку и переменные).
4. Если обёртка не распознана — поведение как сейчас (без регрессии).

**Тесты:** все обёртки по отдельности и в комбинации (`cd X && env A=B
timeout 10 sh -lc 'sed …'`); отсутствие обёртки; команда с `&&`, где вторая
часть — не команда (`cd X && echo done`); сохранение exit-кода (в т.ч. 124
от `timeout`); 100% coverage.

**Golden:** 4 формы — `cd … && sed`, `env … python3`, `timeout … python3`,
`bash -c 'grep …'`.

**Критерий:** `cd X && sed -n '1,10p' f` → `read/sed`; `cd X && grep -n p f`
→ `search/grep`; `cd X && git status` → `git/status`; покрытие 100%;
`audit_sufficiency --strict` = 0; поведение без обёрток не изменилось
(byte-for-byte golden).

**Размер:** M.

### 4.1. `script/python-file` — `python3 <script>`

- **`argv_prefix`:** `("python3", "*")` с проверкой, что второй токен — путь
  к `.py` (или `.venv/bin/python <script>`); исключить `-c` (уже
  `script/python`) и `-m pytest` (уже `test/pytest-module`).
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `{exit, duration_ms, stderr_tail, stdout_key_lines, failed,
  error_lines}`; без полного stdout.
- **View:** первые/последние строки stdout + stderr tail, маркер omitted.
- **Hint:** «полный вывод: --expand ID; следующий шаг: исправить ошибку».
- **Golden:** small / large / empty / error (exit 1) / `--help`.
- **Тесты:** exit 0/1, traceback в stderr, пустой stdout, очень длинный
  вывод, ANSI.
- **Размер:** M.

### 4.2. `script/shell-file` — `bash|sh <script>.sh`

- **`argv_prefix`:** `("bash", "*.sh")`, `("sh", "*.sh")`, `("./*.sh")`;
  исключить `bash -c` (это обёртка, P0).
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** как в 4.1, плюс `script` (имя файла).
- **Golden:** 4 формы; **Тесты:** exit 0/1, `set -e`, stderr.
- **Размер:** S.

### 4.3. `script/powershell-file` — `pwsh|powershell -File …`

- **`argv_prefix`:** `("pwsh", "-NoProfile")`, `("powershell", "-NoProfile")`
  с обязательным `-File`.
- **`answers`:** `verdict_failures`; **`attrs`:** `-Action`, `-TaskNumber`,
  `-ReleaseBranch`, `-TaskBranch`, `-ConfigPath` (из наблюдаемых).
- **Ответ:** `{exit, duration_ms, stderr_tail, stdout_key_lines, action,
  task_number}`.
- **Golden:** 4 формы; **Тесты:** exit 0/1, `-File` отсутствует (не матчить),
  JSON-вывод.
- **Размер:** M.

### 4.4. `php` — generic + phpstan/phpunit

- **`argv_prefix`:** `("php",)`; специализации по подкоманде: `phpstan`
  (tier-b `lint/phpstan`), `phpunit` (tier-b `test/phpunit`), `codecept`,
  `debug.php` → generic.
- **`answers`:** `verdict_failures` для phpstan/phpunit/codecept; generic —
  для остальных.
- **Ответ:** `{exit, errors, failures, tests, assertions, duration_ms,
  stderr_tail, key_lines}`.
- **Golden:** phpstan-ошибка, phpunit-OK, phpunit-FAIL, generic script.
- **Тесты:** парсинг таблицы phpstan, summary PHPUnit, exit-коды.
- **Размер:** M.

### 4.5. `test/unittest` — `python -m unittest`

- **`argv_prefix`:** `("python", "-m", "unittest")`,
  `("python3", "-m", "unittest")`; исключить `pytest`.
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`.
- **Ответ:** `{ran, passed, failed, errors, skipped, duration_ms,
  failed_tests, tracebacks_tail}`.
- **View:** summary + список падений; полный traceback — в view по усечению.
- **Golden:** OK / FAIL / ERROR / discovery-error / `-q`.
- **Тесты:** `Ran N tests`, `FAILED (failures=N, errors=N)`, import error,
  пустой discovery.
- **Размер:** S–M.

### 4.6. `git/grep` — `git grep`

- **`argv_prefix`:** `("git", "grep")`.
- **`answers`:** `inventory`; **`streams`:** `both`.
- **Ответ:** `{files, matches, per_file, truncated}`.
- **Golden:** совпадения / нет совпадений (exit 1) / rev / ошибка.
- **Размер:** S.

### 4.7. `docker/exec` — `docker exec`

- **`argv_prefix`:** `("docker", "exec")`.
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`.
- **Ответ:** `{exit, stderr_tail, stdout_tail, container, inner_command}`.
- **Golden:** ok / inner-error / container-not-running / `-i` + pipes.
- **Размер:** S–M.

### 4.8. `read/wc` — `wc`

- **`argv_prefix`:** `("wc",)`.
- **`answers`:** `inventory`; **`streams`:** `both`;
  **`handles_failure`:** `True`.
- **Ответ:** `{files: [{path, lines, words, bytes}], total_lines}`.
- **Golden:** один файл / несколько / stdin / missing (exit 1).
- **Размер:** S.

### 4.9. `test/node-test` — `node --test`

- **`argv_prefix`:** `("node", "--test")`.
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`.
- **Ответ:** `{tests, pass, fail, duration_ms, failed_tests, reporter}`.
- **Golden:** TAP / spec / dot / fail.
- **Размер:** S.

### 4.10. `sys/ps` — `ps`

- **`argv_prefix`:** `("ps",)`.
- **`answers`:** `inventory`; **`streams`:** `both`.
- **Ответ:** `{processes, count, top_cpu, top_mem, headers}`; cap 50.
- **Golden:** `-eo` / `--sort` / `aux` / пусто.
- **Размер:** S.

### 4.11. `docker/compose` — `docker compose`

- **`argv_prefix`:** `("docker", "compose")`.
- **`answers`:** `verdict_failures` (up/down) / `inventory` (ps/logs).
- **Ответ:** `{services, started, failed, state}`.
- **Golden:** up / down / ps / error.
- **Размер:** S–M.

### 4.12. `sys/diff` — `diff`

- **`argv_prefix`:** `("diff",)`.
- **`answers`:** `change_set`; **`streams`:** `both`.
- **Ответ:** `{files, insertions, deletions, hunks}`.
- **Golden:** различия / одинаковы / missing.
- **Размер:** S.

### 4.13. `git/ls-files` — `git ls-files`

- **`argv_prefix`:** `("git", "ls-files")`.
- **`answers`:** `ref_list`; **`streams`:** `both`.
- **Ответ:** `{files, count, modified?, others?}`.
- **Golden:** все / `--modified` / `--others` / пусто.
- **Размер:** S.

### 4.14. `read/sed` (upgrade)

- **Сейчас:** `truncate_lines(300)`, hint; нет `answers`.
- **Добавить:** `answers: inventory`; `{start, end, lines, eof, omitted,
  next_window}`; для chained — `{windows: [...]}`.
- **Golden:** `1,200p` / `1,$p` / `/pat/,/pat/` / EOF / missing (exit 2).
- **Размер:** S–M.

### 4.15. `search/grep` (upgrade)

- **Сейчас:** группы + `truncate_lines(300)`.
- **Добавить:** `answers: inventory`; `{files, matches, per_file, context,
  truncated}`; обрабатывать `-A/-B/-C` (контекст), `-l`, `-c`, `--include`.
- **Golden:** `-n` / `-A 3` / `-l` / `-c` / no-match (exit 1) / error
  (exit 2).
- **Размер:** M.

### 4.16. `search/rg` (upgrade)

- **Добавить:** `answers: inventory`; `{files, matches, per_file, globs,
  truncated}`; ANSI-strip; `--glob`, `-l`, `-c`.
- **Golden:** как grep + `--glob`.
- **Размер:** M.

### 4.17. `read/cat` (upgrade)

- **Сейчас:** окно 100+20.
- **Добавить:** `answers: inventory`; `{lines, first_lines, last_lines,
  truncated, next_window}`; `-n` сохраняет нумерацию.
- **Golden:** small / large / binary / `-n` / missing.
- **Размер:** S.

### 4.18. `read/head`, `read/tail` (upgrade)

- **Добавить:** `answers: inventory`; `{direction, lines, range}`;
  `tail -f` — исключить (noise).
- **Golden:** head / tail / `tail -n +N` / missing.
- **Размер:** S.

### 4.19. `search/find` (upgrade)

- **Сейчас:** preview 120+30.
- **Добавить:** `answers: inventory`; `{total, files, dirs, truncated,
  top_paths}`; `-name/-type/-maxdepth`; permission denied → `verdict: warn`.
- **Golden:** `-name` / `-type` / `-maxdepth` / permission / huge.
- **Размер:** M.

### 4.20. `search/ls` (upgrade)

- **Сейчас:** preview 120+30; `search/ls-la` уже даёт inventory.
- **Добавить:** `answers: inventory` для простого `ls`/`-l`:
  `{entries, dirs, files, links, hidden, bytes}`; использовать парсер
  `ls-la` для `-l`/`-la`.
- **Golden:** plain / `-l` / `-la` / empty / permission.
- **Размер:** S–M.

### 4.21. `git/diff` (upgrade)

- **Сейчас:** `change_set`, удаление `index …`.
- **Добавить:** ответы под `--stat` (статистика), `--check` (whitespace-
  ошибки, exit 1), `-U0`; `{files, insertions, deletions, hunks, binary,
  lockfile}`.
- **Golden:** обычный / `--stat` / `--check` / `-U0` / binary.
- **Размер:** M.

### 4.22. `git/show` (upgrade)

- **Сейчас:** `history` — неверно для `REV:PATH`.
- **Добавить:** ветвление: `REV:PATH` → `inventory` (окно файла);
  коммит → `history`; `--stat` → статистика.
- **Golden:** `rev:path` / commit / `--stat` / missing (exit 128).
- **Размер:** M.

### 4.23. `git/log` (upgrade)

- **Сейчас:** `history`, дефолт `-n 10`.
- **Добавить:** `-L A,B:FILE` → история строк с диффами; `--stat` → файлы;
  `{commits, authors, range, files}`.
- **Golden:** `--oneline` / `-L` / `--stat` / пусто.
- **Размер:** M.

## 5. Порядок реализации

| Этап | Что | Доказательство | Эффект |
|---|---|---|---|
| **P0** | wrapper-aware dispatch (4.0) | 31.8% токенов — обёртки | существующие плагины матчатся на `cd … && …` |
| **P1** | `script/python-file`, `script/shell-file`, `script/powershell-file`, `php` (4.1–4.4) | 6.4% токенов проектных скриптов | generic-ответ вместо полных чтений |
| **P2** | `test/unittest`, `git/grep`, `docker/exec`, `read/wc`, `test/node-test`, `sys/ps`, `docker/compose`, `sys/diff`, `git/ls-files` (4.5–4.13) | 0.04–0.58% на семейство | точечные плагины по объёму |
| **P3** | answers для read/search/git-плагинов (4.14–4.23) | 16.1 + 9.7 + 5.3 + 3.2 + 3.5 + 2.8 + 2.2% | закрывает аргументы, которые сейчас теряются |
| **P4** | повторный замер | — | сравнение покрытия, `F`, `realized` |

Внутри P2 порядок — по токенам; `test/unittest` и `git/grep` уже есть в
реестре как tier-a/b, их реализация дешевле новых семей.

Внутри P3 приоритет — по токенам: `sed` (16.1%), `grep` (9.7%), `rg` (5.3%),
`ls` (3.5%), `cat` (3.2%), `git diff` (2.8%), `git show` (2.2%).

## 6. Чего не делать

- **Не делать плагины на `echo`, `cd`, `for`, `rm`, `cp`, `umask`, `sleep`** —
  тривиальный shell, pass-through/generic.
- **Не делать отдельный плагин на каждый проектный скрипт** — только
  generic-ответ (D10).
- **Не ломать byte-for-byte golden**: любое изменение view/hint — новый
  golden явным коммитом.
- **Не ослаблять гейты**: `error_cases ≥ 0`, `audit_plugins --strict`,
  `audit_sufficiency --strict`, coverage 100%.

## 7. Приёмка этапа

1. P0: обёртки `cd/env/timeout/bash -c` матчатся существующими плагинами;
   тесты и golden зелёные; регрессии нет.
2. P1: generic-ответ покрывает ≥80% вызовов `python3 <script>` на выборке;
   `audit_sufficiency --strict` = 0.
3. P2: каждый новый плагин — golden ≥4 форм, `audit_plugins --strict` = 0,
   `audit_sufficiency --strict` = 0.
4. P3: у read/search/git-плагинов есть `answers` под наблюдаемые аргументы;
   ответ достаточен без `stdout.path` (6.20).
5. Итог: доля токенов, закрываемых плагинами (без обёрток), выросла;
   `F` и `realized` измерены на новом окне; `benchmark/kilo-command-coverage.md`
   обновлён.

# 26. Разработка плагинов по реальной истории Kilo (все проекты)

**Статус:** ВЫПОЛНЕН 2026-12-11 (T00.1–T00.6, T01–T13, T20–T25; инварианты «без тупиков» проверены реплеем всей истории — [../../benchmark/17-kilo-replay.md](../../benchmark/17-kilo-replay.md)) · **Дата:** 2026-12-11 · **Источник:**
`benchmark/kilo-history-stats.json` (47 869 вызовов, 897 сессий, 701 семейство,
41 222 уникальных команды, 19 064 набора аргументов, 28 381 705 токенов),
`benchmark/kilo-command-coverage.md` · **Зависимости:** [20](20-plugin-tools.md),
[21](21-plugin-implementation.md), [22](22-plugin-hardening.md) (контракт
6.17–6.37), [25](25-full-read-reduction.md), `doc/constitution.md`.
**Задачи реализации:** [26-plugin-tasks.md](26-plugin-tasks.md).

Сессии в статистике — старые: команды шли напрямую, минуя multi-cli. План
строится по трём осям: **вывод команды** (что печатает, как флаги меняют
формат, что извлекать), **аргументы** (какие наборы флагов агенты реально
используют) и **обёртки** (`cd … && …`, `env`, `timeout`, `bash -c`, которые
сейчас не матчатся по `argv_prefix`).

## 0. Аудит плана по конституции и политикам

Первая версия плана (коммит `478dc39a`) нарушала действующий контракт ответа
и принятые решения плана 22. Ниже — все найденные расхождения и исправления;
исправленная версия учитывает их с самого начала.

| № | Правило | Что было в плане | Исправление |
|---|---|---|---|
| A1 | **6.17 vs D4** | План требовал `answers` у всех, но D4 (план 22 §0, каталог) разрешает `answers: none` для `read/*`, `gh/api`, `search/*` | Кодифицировать D4 в 6.17: перечень content-delivery доменов — единственное исключение; иначе 6.17 и каталог противоречат друг другу |
| A2 | **D4 (read/\*)** | P3 предлагал `answers: inventory` для `read/sed`, `read/cat`, `read/head`, `read/tail` | Убрать: `read/*` — content delivery, digest остаётся основной формой; обогащать digest (окна, маркеры, EOF), а не answer |
| A3 | **D4 (search/\*)** | P3 предлагал `answers: inventory` для `search/grep`, `rg`, `find`, `ls` | Убрать: `search/*` — совпадения с byte-range groups, answer-only обрезал бы содержимое. Исключение — уже принятый `search/ls-la` (`inventory`), его не трогаем |
| A4 | **6.18 (домены)** | `read/wc` → `inventory`, `docker/exec` → `verdict_failures`, `sys/diff` → `change_set`, `docker/compose` → смешанные `verdict_failures`/`inventory` | Привести к доменам: `sys/wc` → `inventory`; `docker/exec` → `inventory`; `sys/diff` → `inventory`; `docker/compose` → `inventory` для всех подкоманд (у плагина ровно один `answers`) |
| A5 | **6.18 + D4** | `git/grep` → `locations`, `git/ls-files` → `ref_list` | Оба — content/list delivery: добавить в D4-whitelist (`answers: none`), digest остаётся. `ref_list` требует items `<name> <sha|url>`, а `ls-files` отдаёт пути — slug не подходит |
| A6 | **6.19 (канонический формат)** | В ответах фигурировали внутренние ключи: `per_file`, `stderr_tail`, `tracebacks_tail`, `stdout_key_lines`, `duration_ms` | Опубликованный ответ — только `verdict`, `counts`, `items`/`item`, `omitted`, `where`. Внутренние поля — реализация, наружу не выходят |
| A7 | **6.19/6.21 (verdict)** | `verdict: warn` для permission denied | Допустимые значения: `ok|failed|empty|partial|unknown`. Ошибки доступа без потери результата — `partial`; пустой результат — `empty` |
| A8 | **6.16/6.18/6.26/6.37 (hint)** | `Hint: «полный вывод: --expand ID; следующий шаг: исправить ошибку»` | Hint — статический справочник без директив и без данных из вывода; путь допустим в `hint` (не в `hint_ok`) и только как ссылка на артефакт |
| A9 | **6.25 (golden)** | «Golden ≥4 форм» без упоминания `answers`/`expect_answer` | Для каждого не-exempt плагина golden обязан содержать `answers` и `expect_answer`; обязателен тест достаточности (ответ из view без `stdout`) |
| A10 | **6.8 (реестр)** | Не указано, куда регистрировать плагины | Новый плагин = golden-манифест + `tests/ratchet_known_plugins.json` + сэмпл в `tests/samples/` + строка в `doc/state/06-plugin-catalog.md` |
| A11 | **6.10/6.12 (applied)** | P0 добавлял разворачивание обёрток без документации | Новые `applied`-записи (`unwrap:cd`, `unwrap:env`, `unwrap:timeout`, `unwrap:shell`) описать в `doc/state/11-data-formats.md`; новых `status`/`state`/`format` не вводить (6.15) |
| A12 | **6.2/6.6 (семантика команды)** | P0 предлагал «исполнять команду с сохранённым cwd/env/timeout» | Запрещено: разворачивание — только для матчинга и разбора вывода. Команда исполняется ровно в том виде, в котором пришла (shell сам применяет `cd`/`env`/`timeout`); exit/status не редактируются |
| A13 | **6.23 (бюджет ответа)** | Не указано, что ответ может проиграть digest'у | Answer публикуется всегда, когда плагин может ответить, но если digest компактнее/полнее — публикуется digest (`answer_kept_digest`), а `verdict` всё равно попадает в `processing.verdict` |
| A14 | **6.34 (пустота)** | `on_empty: ok` для `grep` без совпадений | Пустой вывод при exit ≠ 0 — это `status: error`, политика `on_empty` к нему не применяется. Для «нет совпадений» ответ обязан дать `verdict: empty` (или digest с явным `counts: 0`), а не полагаться на `on_empty` |
| A15 | **6.29 (нет I/O)** | «Признак EOF» и «следующее окно» могли читаться из файла | Все признаки считаются из запрошенного диапазона и числа полученных строк; плагин не читает файлы и не ходит в сеть |
| A16 | **6.18 (`script_result`)** | План использовал `script_result`, но в `_answers.SLUGS` его нет | Добавить slug и строитель в `_answers.py` (+ тесты); конституция 6.18 уже содержит `script_result`, правки конституции не нужно |
| A17 | **6.24 (отказ)** | Для `git show REV:PATH` предлагалось «ветвление» ответов | У плагина один `answers`; для файловой формы нужен явный механизм «digest остаётся» (content-delivery fallback), иначе движок публикует `skipped_no_answer` и теряет окно. Отдельная правка движка + уточнение 6.24 |
| A18 | **6.36/матчинг** | `("bash", "*.sh")`, `("pwsh", "-NoProfile")`, три префикса у одного класса | `*` в `argv_prefix` матчит ровно один токен, суффиксов и пропуска флагов нет; у класса один `argv_prefix`. Использовать `("bash", "*")` + guard в `transform`, синонимы — отдельные классы (как `pip`/`pip3`) |
| A19 | **6.35 (caption)** | Caption не был указан для новых плагинов | Каждый плагин обязан объявить `caption` — ASCII English, ≤ 80 символов |
| A20 | **4.20.5/2.6** | Формулировок «безопасно» в плане нет | Сохранить: ни обещаний безопасности, ни оценок в hint/view/items |

**Итог аудита:** из 20 пунктов 6 требуют правки конституции/движка/документов
(A1, A11, A12, A16, A17, A18), остальные — исправления в самом плане. Все
исправления внесены ниже.

## 1. Какие плагины добавляются

### 1.1. Новые плагины (13)

| # | Плагин | `argv_prefix` | `answers` | Доказательство (вызовов / токенов) |
|---:|---|---|---|---:|
| 1 | `script/python-file` | `("python3", "*")` | `script_result` | `python3 <script>` — 2 612 / 1 071 148 (3.77%) |
| 2 | `script/bash-file` | `("bash", "*")` | `script_result` | `.sh` — 592 / 361 554 (1.27%) |
| 3 | `script/pwsh-file` | `("pwsh", "*")` | `script_result` | `pwsh`+`powershell` — 547 / 199 185 (0.70%) |
| 4 | `php` | `("php",)` | `script_result` | `php` — 480 / 178 989 (0.63%) |
| 5 | `test/unittest` | `("*", "-m", "unittest")` | `verdict_failures` | 253 / 165 736 (0.58%) |
| 6 | `git/grep` | `("git", "grep")` | none (D4) | 235 / 163 960 (0.58%) |
| 7 | `docker/exec` | `("docker", "exec")` | `inventory` | 790 / 165 450 (0.58%) |
| 8 | `sys/wc` | `("wc",)` | `inventory` | 272 / 159 001 (0.56%) |
| 9 | `test/node-test` | `("node", "--test")` | `verdict_failures` | 87 / 84 804 (0.30%) |
| 10 | `sys/ps` | `("ps",)` | `inventory` | 83 / 91 062 (0.32%) |
| 11 | `docker/compose` | `("docker", "compose")` | `inventory` | 53 / 43 245 (0.15%) |
| 12 | `sys/diff` | `("diff",)` | `inventory` | 28 / 40 944 (0.14%) |
| 13 | `git/ls-files` | `("git", "ls-files")` | none (D4) | 61 / 10 202 (0.04%) |

Синонимы (`python`, `.venv/bin/python`, `sh`, `powershell`, `phpunit`,
`phpstan`) — отдельные классы с тем же `transform` (паттерн `pip`/`pip3`),
добавляются по мере необходимости; в базовый объём не входят.

### 1.2. Не плагины

- **P0 — wrapper-aware dispatch** (движок): разворачивание `cd … && …`, `env`,
  `timeout`, `bash -c` **только для матчинга и разбора вывода**; исполнение и
  exit не меняются.
- **P3 — обогащение digest** существующих `read/*` и `search/*`: окна, маркеры
  усечения, контекст, группировка. `answers` они не объявляют (D4).
- **Исправление дефекта `git/show`** для `REV:PATH` (A17) — отдельная задача,
  не новый плагин.

### 1.3. Отложено

- `lint/phpstan`, `test/phpunit`: префикс не выражает формы вида
  `php -d key=val tools/phpunit.php` (`*` матчит один токен, пропуск флагов
  невозможен). Сначала generic `php` (script_result), специализация — после
  решения о расширении матчинга или перечисления точных префиксов.
- `docker/compose` с раздельными `answers` для `up`/`ps` — невозможно: один
  класс, один `answers`.

## 2. Контекст: что показала история

### 2.1. Объёмы и форма вывода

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

Наблюдения по форме вывода:

- `sed`/`cat` — длинные строки (p50 849/673 токенов): это чтение файлов,
  digest обязан отдавать **окно**, а не полный текст.
- `grep`/`rg` — средние (p50 275/339), p95 1.7–2.4K: списки совпадений,
  группировка по файлам обязательна.
- `git diff`/`git show` — p95 4.7K/3.3K: диффы и файлы на ревизии.
- `ls`/`find` — короткие (p50 156/111), но много вызовов; ошибки 2.7%/3.2%
  (недоступные каталоги) — `handles_failure` обязателен.
- `docker exec`/`php` — p50 71/83: короткие статусы, но p95 до 1.2K.
- `ps` — p50 167, но p95 **8 768**: редкие тяжёлые вызовы с полным `args`.

### 2.2. Что внутри обёрток `cd … && …`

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

## 3. Анализ вывода и атрибутов по семействам

### 3.1. `sed` — чтение диапазона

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

**Что извлекать в digest:** границы запрошенного окна, число полученных
строк, маркер «до EOF» (строк меньше, чем просили), omitted, следующее окно.
Плагин **не** читает файл и не считает общее число строк.

**Edge cases:** `sed -n '1,200p'` на 50-строчном файле → 50 строк (EOF);
диапазон `100,50` → пусто; chained-команда → отдельные окна; строки >4K —
резать по маркеру; файл без завершающего `\n`.

### 3.2. `grep` — поиск с контекстом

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
(пустой stdout), **2** — ошибка (нет файла, неверный regex) в stderr.
Бинарные файлы дают `Binary file PATH matches`.

**Что извлекать в digest:** группы по файлам, счётчики, контекст `-A/-B/-C`,
явное «нет совпадений» (exit 1 — не ошибка). Answer не объявляется (D4).

**Edge cases:** пустой результат (exit 1) → `status: error`, digest пуст,
`hint` подсказывает `grep -c`/`--include`; бинарный файл; контекстные
разделители; regex-ошибка (exit 2) → `verdict: failed` через `errors`.

### 3.3. `rg` — поиск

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

**Вывод:** как у `grep`, но ANSI-цвета включаются при tty; в пайпе — без
цветов. Exit 0/1/2 аналогично `grep`. `--heading` агенты почти не используют.

**Что извлекать в digest:** группы, счётчики, glob-фильтры. Answer не
объявляется (D4).

**Edge cases:** ANSI-коды (движок срезает до плагина), бинарные
пропускаются, `.gitignore` уважается (совпадений может не быть там, где
`grep` их находит).

### 3.4. `ls` — листинг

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

**Что извлекать в digest:** записи, dirs/files/links, hidden, bytes, cap 200
с маркером. `search/ls-la` уже делает это через `inventory`; для `search/ls`
использовать тот же парсер в digest.

**Edge cases:** >200 записей; device-файлы (major/minor не считать байтами);
пустой каталог; `ls` нескольких каталогов — заголовки `DIR:`.

### 3.5. `cat` — чтение файла

**Формы:** `cat FILE`, `cat -n FILE`, `cat FILE1 FILE2`, `cat -`.

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| (без аргументов) | содержимое как есть | 323 |
| `-n` | номера всех строк (включая пустые), формат `     1\tTEXT` | 70 |
| `-b` | номера только непустых строк | часть |
| `-A`/`-v` | непечатаемые символы | часть |
| `-120`/`-60` | `\| head -N` (не флаг cat) | 7 / 18 |
| `---; -n` | цепочка | 19 |

**Вывод:** содержимое без изменений; `-n` добавляет номера (6 знаков + TAB);
несколько файлов склеиваются без разделителя. Ошибка
`cat: FILE: No such file or directory`, **exit 1**.

**Что извлекать в digest:** окно, первые/последние строки, маркер усечения,
следующее окно; `-n` сохраняет нумерацию.

**Edge cases:** бинарный файл (не резать по строкам), длинные строки, файл
без завершающего `\n`, несколько файлов.

### 3.6. `head` / `tail` — окна

**Формы:** `head -n N FILE`, `head -N FILE`, `tail -n N FILE`, `tail -N FILE`,
`tail -n +N FILE`, `tail -f` (следование — шум).

| Атрибут | Влияние на вывод | Вызовов |
|---|---|---:|
| `-n N` | первые/последние N строк | 188 / 81 |
| `-N` | то же | часть |
| `-n +N` | с N-й строки до конца | часть |
| `-f` | следование (не чтение) — исключить | часть |

**Вывод:** первые/последние N строк; для `tail -n +N` — от N до конца.
Ошибка в stderr, **exit 1**.

**Что извлекать в digest:** направление и границы окна.

### 3.7. `find` — поиск файлов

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

**Что извлекать в digest:** total, files/dirs, cap 200 + omitted, топ путей.
Answer не объявляется (D4).

**Edge cases:** permission denied (не считать пустым результатом), `-exec`
(не парсить как пути), огромные деревья, пути с пробелами.

### 3.8. `wc` — счётчики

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

**Что извлекать:** `inventory`: `counts: files=N lines=M words=K bytes=B`,
`items: file=<path> lines=N`.

### 3.9. `git diff` — изменения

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
`FILE:LINE: trailing whitespace.`; **exit 1**, если найдены проблемы.
Обычный `git diff` — exit 0 даже при наличии изменений (без `--exit-code`).

**Что извлекать:** `change_set`: counts added/modified/deleted/untracked,
items `<kind> <path> +N -M`; для `--check` — items `<path>:<line> trailing
whitespace`; verdict failed при exit 1.

**Edge cases:** бинарные файлы, переименования, смена режима, lockfile-блоки,
огромные диффы (p95 4.7K).

### 3.10. `git show` — ревизия/файл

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

**Что извлекать:** для коммита — `history` (counts commits, items
`<sha> <author> <subject>`); для `REV:PATH` — digest-окно файла, **не**
history. Ответ `commits=0` для файла — дефект (A17).

**Edge cases:** бинарный файл, отсутствие ревизии/пути, большой файл
(p95 3.3K), `| sed -n` в цепочке.

### 3.11. `git log` — история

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
отключается `GIT_PAGER=cat` (уже есть).

**Что извлекать:** `history`: counts commits, items `<sha> <subject>`;
`-L` — те же items + маркер диапазона.

### 3.12. `git grep` и `git ls-files`

| Команда | Вывод | Exit | Форма |
|---|---|---:|---|
| `git grep -n [-E] [-i] [-o] PAT [REV] [-- PATHS]` | `PATH:LINE:TEXT` | 0/1 | digest по файлам (D4, без answer) |
| `git ls-files [--modified\|--others\|--stage]` | пути по одному | 0 | digest-список (D4, без answer) |

Аргументы `git grep`: `-- -nE` (37), `-- -E -n` (56), `-- -40 -n` (10).
Аргументы `git ls-files`: без фильтров (61 вызов / 10 202 токена).

### 3.13. Тесты: `unittest` и `node --test`

**`python3 -m unittest discover -s DIR -p 'test_*.py' -v`** (60 вызовов),
`-m -p -s -v` (35), `-q -s` (16). Вывод:
`test_name (module.Class.test) … ok` или `FAIL`/`ERROR`, затем
`Ran N tests in X.XXXs` и `OK` / `FAILED (failures=N, errors=N)`;
**exit 0/1**. Ошибки импорта/обнаружения — в stderr, exit 1.

**`node --test --test-concurrency=1 --test-reporter=dot|spec|tap FILES…`**
(87 вызовов). Вывод TAP/spec/dot: `TAP version 13`, `ok N - name`,
`duration_ms`, план `1..N`, summary `# tests N`, `# pass N`, `# fail N`,
`# duration_ms …`; **exit 0/1**.

**Что извлекать:** `verdict_failures`: counts passed/failed/skipped/errors,
items — только FAIL/ERROR/`not ok` строки + первые строки traceback.

### 3.14. `php` — PHP-инструменты

| Форма | Вывод | Exit |
|---|---|---:|
| `php -d key=val script.php args` | stdout/stderr скрипта | код скрипта |
| `php vendor/bin/phpstan analyse -c phpstan.neon …` | таблица ошибок + summary | 0/1 |
| `php tools/phpunit.php --core --filter '…'` | PHPUnit: `OK (N tests, M assertions)` / `FAILURES!` | 0/1 |
| `php vendor/bin/codecept run …` | Codeception: `OK`/`FAIL` | 0/1 |
| `php bin/debug.php …` | произвольный вывод | код скрипта |

**Что извлекать:** generic `script_result` (counts lines/errors, items —
строки ошибок). Специализации phpstan/phpunit отложены (§1.3).

### 3.15. `docker exec` и `docker compose`

| Команда | Вывод | Exit | Что извлекать |
|---|---|---:|---|
| `docker exec [-i] CONTAINER sh -lc '…'` | stdout/stderr внутренней команды | код внутренней команды | `inventory`: `container=…`, `exit=…`, строки ошибок |
| `docker compose up -d` | `Container … Started` / `Running` / `Healthy` | 0/1 | `inventory`: `service=… state=…` |
| `docker compose ps` | таблица контейнеров | 0 | `inventory`: counts containers |
| `docker compose logs` | логи сервисов | 0 | digest + inventory |

Аргументы `docker exec`: `sh -lc '…'` (158), `sh -c '…'` (81), `-i -lc` (2),
`-n` (14). `docker compose` — 53 вызова / 43 245 токенов, чаще `up -d`.

### 3.16. `ps` — процессы

**Формы:** `ps -eo pid,ppid,stat,comm,%cpu,%mem,args --sort=-%cpu`, `ps aux`.

**Вывод:** заголовок `PID COMMAND …`, затем строки; в пайпе — без цветов.
**Exit 0**. Аргументы: `--sort -eo` (4), `-eo` (4), `--cols --sort -eo` (2).

**Что извлекать:** `inventory`: counts processes, items
`pid=<pid> cpu=<%> mem=<%> cmd=<…>` (top 20); digest cap 50 строк.

### 3.17. `pwsh` / `powershell` — проектные скрипты

**Формы:** `pwsh -NoProfile -ExecutionPolicy Bypass -File script.ps1
-Action … -TaskNumber …`, `powershell -NoProfile … -File …`.

**Вывод:** stdout/stderr скрипта (часто JSON или таблицы), **exit** код
скрипта. Ошибки PowerShell — в stderr.

**Что извлекать:** `script_result`: counts lines/errors, items — строки
ошибок; атрибуты `-Action/-TaskNumber/...` отражаются в `applied` (`attr:…`).

### 3.18. `python3 <script>` и `.sh` — проектные скрипты

**Формы:** `python3 script.py args`, `python3 -m module`,
`.venv/bin/python script.py`, `bash script.sh`, `sh -lc '…'`, `./script.sh`.

**Вывод:** произвольный stdout/stderr; **exit** код. Ошибки — в stderr.

**Что извлекать:** `script_result`: counts lines/errors, items — только
строки ошибок; полный stdout не публикуется.

### 3.19. Обёртки `cd` / `env` / `timeout` / `bash -c`

| Обёртка | Пример | Что делает с выводом |
|---|---|---|
| `cd DIR && CMD` | `cd proj && sed -n '1,200p' file` | меняет cwd, вывод CMD |
| `env A=B CMD` | `PYTHONDONTWRITEBYTECODE=1 python3 …` | задаёт env, вывод CMD |
| `timeout N CMD` | `timeout 180 python3 check.py` | вывод CMD, exit 124 при таймауте |
| `bash -c '…'` / `sh -lc '…'` | `sh -lc 'grep …'` | вывод внутренней команды |
| `nohup`/`nice` | `nohup CMD` | вывод CMD |

**Проблема:** `_dispatch.tokenize` видит `['cd', 'proj', '&&', 'sed', …]` и
не матчит `read/sed`. P0 (§5.1) разворачивает обёртки **для матчинга**.

## 4. Матрица ответов по 6.18

Публикованный ответ — канонический `view.format: answer` (6.19): только
`verdict`, `counts`, `items`/`item`, `omitted`, `where`; value ≤ 120, строка
≤ 200, ≤ 20 items (list-like ≤ 200), view ≤ 40 строк (list-like ≤ 250).
Внутренние поля (`per_file`, `stderr_tail`, `tracebacks_tail`) в ответ не
выходят.

| Плагин | `answers` | Обязательные counts | items (формат) |
|---|---|---|---|
| `script/python-file` | `script_result` | `lines`, `errors` | только строки ошибок |
| `script/bash-file` | `script_result` | `lines`, `errors` | только строки ошибок |
| `script/pwsh-file` | `script_result` | `lines`, `errors` | только строки ошибок |
| `php` | `script_result` | `lines`, `errors` | только строки ошибок |
| `test/unittest` | `verdict_failures` | `passed`, `failed`, `skipped`, `errors` | FAIL/ERROR + traceback |
| `git/grep` | none (D4) | — | digest по файлам |
| `docker/exec` | `inventory` | `exit`, `lines`, `errors` | `container=…`, строки ошибок |
| `sys/wc` | `inventory` | `files`, `lines`, `words`, `bytes` | `file=<path> lines=N` |
| `test/node-test` | `verdict_failures` | `passed`, `failed`, `skipped`, `errors` | `not ok` + traceback |
| `sys/ps` | `inventory` | `processes` | `pid=… cpu=… mem=… cmd=…` |
| `docker/compose` | `inventory` | `services`, `started`, `failed` | `service=… state=…` |
| `sys/diff` | `inventory` | `hunks`, `added`, `deleted` | `hunk=<n> added=<a> deleted=<d>` |
| `git/ls-files` | none (D4) | — | digest-список |

Правила для всех:

- **6.20:** `verdict` однозначный; counts полные; items — всё, что меняет
  решение (ошибки/падения первыми, затем по убыванию счётчика, при равенстве
  по path); `where` — только при усечении/большом источнике (6.37).
- **6.21:** пустота явная: `counts: none`/`0`, `verdict: empty` — «команда
  отработала, значимого вывода нет».
- **6.23:** answer публикуется всегда, когда ответ построен; если digest
  компактнее/полнее — публикуется digest (`answer_kept_digest`), а
  `processing.verdict` всё равно заполняется.
- **6.24:** не может ответить — `skipped_no_answer` + статический hint с
  самым дешёвым способом получить данные.
- **6.26:** items/where — только факты и указатели, без директив и оценок.

## 5. Спецификации плагинов

### 5.0. P0 — wrapper-aware dispatch (движок, не плагин)

**Файлы:** `multi_cli/plugins/_dispatch.py`, `_pyplugin.py`, `_engine.py`.

**Зачем:** 31.8% токенов — `cd … && …`; внутри — существующие плагины. Без
разворачивания обёрток они не матчатся.

**Алгоритм (только матчинг и разбор):**

1. `unwrap_wrappers(tokens) -> (argv, wrappers)`:
   - `cd DIR && …` → снять `cd DIR &&`, запомнить `cwd` как метаданные;
   - `env A=B … CMD` → снять `env`-присваивания, запомнить `env`;
   - `timeout N CMD` → снять `timeout N`, запомнить `timeout`;
   - `bash -c '…'` / `sh -lc '…'` → токенизировать внутреннюю строку;
   - `nohup`/`nice`/`exec` → снять.
2. `match(argv)` использует развёрнутый `argv`; `row.cmd` остаётся исходной
   командой; `row.argv` **не перезаписывается** (внутренний `match_argv`).
3. Исполнение команды не меняется: shell сам применяет `cd`/`env`/`timeout`;
   exit/status/timeout приходят из subprocess и не редактируются (6.2).
4. Нераспознанная обёртка — поведение как сейчас (без регрессии).
5. Новые `applied`-записи: `unwrap:cd`, `unwrap:env`, `unwrap:timeout`,
   `unwrap:shell` — описать в `doc/state/11-data-formats.md` (6.12). Новых
   `status`/`state`/`format` не вводить (6.15).

**Сопутствующие правки движка (обязательные):**

- **Refuse-safe answers (6.27):** если `transform` вернул `doc.refuse(...)`,
  движок не строит answer и не публикует `skipped_no_answer`; публикуется
  `original` (форма `refuse`), `applied: refuse:<reason>`. Иначе широкий
  префикс (`python3 --version`) теряет вывод.
- **Content-delivery fallback (6.24):** если плагин объявил `answers`, но
  инвокация — content delivery (`git show REV:PATH`), digest остаётся,
  `applied: answer_kept_digest`, `state: applied`; это не отказ. Требует
  уточнения 6.24 (см. §7).

**Тесты:** все обёртки по отдельности и в комбинации (`cd X && env A=B
timeout 10 sh -lc 'sed …'`); отсутствие обёртки; `cd X && echo done`;
сохранение exit (в т.ч. 124 от `timeout`); `row.argv` не изменился; 100%
coverage.

**Golden:** `cd … && sed`, `env … python3`, `timeout … python3`,
`bash -c 'grep …'`, `python3 --version` (refuse), `git show rev:path`
(content-delivery fallback).

**Критерий:** `cd X && sed -n '1,10p' f` → `read/sed`; `cd X && grep -n p f`
→ `search/grep`; `cd X && git status` → `git/status`; поведение без обёрток
не изменилось (byte-for-byte golden); `audit_sufficiency --strict` = 0.

**Размер:** M.

### 5.1. `script/python-file` — `python3 <script>.py`

- **`argv_prefix`:** `("python3", "*")`; `exclude_argv=("-c", "-m")`; guard:
  если `argv[1]` начинается с `-` или не заканчивается на `.py` —
  `doc.refuse("not a script file")` (оригинал сохраняется).
- **`answers`:** `script_result`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `verdict`, `counts: lines=N errors=M`, `items` — только строки
  ошибок, `where` при усечении.
- **Digest:** первая строка `lines: N errors: M`, окно stdout + stderr tail,
  маркер omitted; полный stdout не публикуется.
- **Content delivery:** при exit 0 и непустом stdout answer не строится —
  digest остаётся (6.20/6.24), иначе `ok lines=N` заменил бы результат.
- **Hint:** `полный вывод: stdout.path; traceback: stderr.path`;
  **hint_ok:** `script finished; output summarized`.
- **Golden:** small / large / empty / error (exit 1) / traceback /
  `--version` (refuse) — с `answers`/`expect_answer`.
- **Тесты:** exit 0/1, traceback, пустой stdout, длинный вывод, ANSI.
- **Caption:** `python script output summary`.
- **Размер:** M.

### 5.2. `script/bash-file` — `bash <script>.sh`

- **`argv_prefix`:** `("bash", "*")`; `exclude_argv=("-c",)`; guard: суффикс
  `.sh`/`.bash`, иначе `doc.refuse("not a script file")`.
- **Контракт:** как 5.1 (`script_result`, both, handles_failure, warn).
- **Ответ:** `counts: lines=N errors=M`, items — строки ошибок, `script=…`.
- **Golden:** 4 формы + refuse (`bash -c`).
- **Caption:** `bash script output summary`.
- **Размер:** S.

### 5.3. `script/pwsh-file` — `pwsh -File <script>.ps1`

- **`argv_prefix`:** `("pwsh", "*")`; guard: наличие `-File`, иначе
  `doc.refuse("not a script file")`. Синоним `powershell` — отдельный класс
  (P1.1b, по объёму).
- **`answers`:** `script_result`; **`attributes`:** `-Action`, `-TaskNumber`,
  `-ReleaseBranch`, `-TaskBranch`, `-ConfigPath` (отражаются в `applied`
  как `attr:<KEY>`).
- **Ответ:** `counts: lines=N errors=M`, items — строки ошибок,
  `action=… task=…`.
- **Golden:** 4 формы + refuse (`pwsh -Command`).
- **Caption:** `powershell script output summary`.
- **Размер:** M.

### 5.4. `php` — generic PHP-скрипты

- **`argv_prefix`:** `("php",)`; guard: `argv[1]` — путь к скрипту, иначе
  `doc.refuse("not a script file")` (`php -v`, `php -m`, `php --ini`).
- **`answers`:** `script_result`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: lines=N errors=M`, items — строки ошибок.
- **Golden:** ok / error / empty / `php -v` (refuse) / `tools/phpunit.php`
  (generic, без специализации).
- **Caption:** `php script output summary`.
- **Размер:** S–M.

### 5.5. `test/unittest` — `python -m unittest`

- **`argv_prefix`:** `("*", "-m", "unittest")` (покрывает `python`/`python3`);
  `exclude_argv` не нужен.
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: passed=N failed=N skipped=N errors=N`; items —
  `FAIL:`/`ERROR:` строки + первые строки traceback; `where` при усечении.
- **Парсинг:** `Ran N tests in X.XXXs`; `OK` → passed=N; `FAILED
  (failures=F, errors=E)`; `skipped=N`; без итоговой строки — по заголовкам
  `FAIL`/`ERROR`.
- **Golden:** OK / FAIL / ERROR / import-error / `-q` / пустой discovery.
- **Caption:** `unittest summary and failures`.
- **Размер:** S–M.

### 5.6. `git/grep` — `git grep`

- **`argv_prefix`:** `("git", "grep")`.
- **`answers`:** none (D4, content delivery); **`streams`:** `both`;
  **`handles_failure`:** `True` (exit 1 = нет совпадений, не сбой).
- **Digest:** группы по файлам (`PATH:LINE:TEXT`), счётчики в заголовке
  группы, cap + маркер; без совпадений — пустой digest + hint (`grep -c`,
  `--include`).
- **Golden:** совпадения / нет совпадений (exit 1) / rev / ошибка (exit 2).
- **Caption:** `git grep matches grouped by file`.
- **Размер:** S.

### 5.7. `docker/exec` — `docker exec`

- **`argv_prefix`:** `("docker", "exec")`.
- **`answers`:** `inventory`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: exit=N lines=M errors=K`; items —
  `container=<name>`, строки ошибок внутренней команды.
- **Content delivery:** при exit 0 и непустом stdout answer не строится —
  digest остаётся; stdout внутренней команды — сам результат.
- **Digest:** stdout tail + stderr tail, маркер omitted; `-i`/pipes — как
  есть.
- **Golden:** ok / inner-error / container-not-running / `-i` + pipes.
- **Caption:** `docker exec result and errors`.
- **Размер:** S–M.

### 5.8. `sys/wc` — `wc`

- **`argv_prefix`:** `("wc",)`; домен `sys` (inventory), не `read`.
- **`answers`:** `inventory`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: files=N lines=M words=K bytes=B`; items —
  `file=<path> lines=N words=… bytes=…`.
- **Golden:** один файл / несколько / stdin / missing (exit 1).
- **Caption:** `wc line word byte counts`.
- **Размер:** S.

### 5.9. `test/node-test` — `node --test`

- **`argv_prefix`:** `("node", "--test")`.
- **`answers`:** `verdict_failures`; **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: passed=N failed=N skipped=N errors=N`; items —
  `not ok` строки + первые строки diagnostic.
- **Парсинг:** TAP (`# pass/# fail/# skipped`), spec (`✔`/`✖`), dot —
  fallback к итоговым `# tests/# pass/# fail`.
- **Golden:** TAP / spec / dot / fail.
- **Caption:** `node test summary and failures`.
- **Размер:** S.

### 5.10. `sys/ps` — `ps`

- **`argv_prefix`:** `("ps",)`.
- **`answers`:** `inventory`; **`streams`:** `both`;
  **`handles_failure`:** `False`; **`on_empty`:** `warn`.
- **Ответ:** `counts: processes=N`; items — top-20
  `pid=<pid> cpu=<%> mem=<%> cmd=<…>`; `where` при усечении.
- **Digest:** таблица, cap 50 строк, маркер omitted.
- **Golden:** `-eo` / `--sort` / `aux` / пусто.
- **Caption:** `ps process table and top cpu`.
- **Размер:** S.

### 5.11. `docker/compose` — `docker compose`

- **`argv_prefix`:** `("docker", "compose")`.
- **`answers`:** `inventory` (все подкоманды); **`streams`:** `both`;
  **`handles_failure`:** `True`; **`on_empty`:** `warn`.
- **Ответ:** `counts: services=N started=M failed=K`; items —
  `service=<name> state=<state>`.
- **Golden:** up / down / ps / logs / error.
- **Caption:** `docker compose service states`.
- **Размер:** S–M.

### 5.12. `sys/diff` — `diff`

- **`argv_prefix`:** `("diff",)`.
- **`answers`:** `inventory`; **`streams`:** `both`;
  **`handles_failure`:** `False` (exit 1 — норма, recovery не нужен);
  **`on_empty`:** `warn`.
- **Важно:** `diff` возвращает **1 при наличии различий** — это не ошибка;
  `verdict: ok`/`partial` с counts. **2** — ошибка (нет файла), `verdict:
  failed`.
- **Ответ:** `counts: hunks=N added=M deleted=K`; items —
  `hunk=<n> added=<a> deleted=<d>`; при `-u` — file headers.
- **Content delivery:** при наличии различий (exit 1) digest остаётся,
  answer не строится; содержимое diff — сам результат.
- **Golden:** различия (exit 1) / одинаковы (exit 0) / missing (exit 2).
- **Caption:** `diff hunk and line counts`.
- **Размер:** S.

### 5.13. `git/ls-files` — `git ls-files`

- **`argv_prefix`:** `("git", "ls-files")`.
- **`answers`:** none (D4, list delivery); **`streams`:** `both`;
  **`handles_failure`:** `False`; **`on_empty`:** `warn`.
- **Digest:** путь на строку, cap + маркер; `--modified`/`--others` —
  заголовки секций.
- **Golden:** все / `--modified` / `--others` / пусто.
- **Caption:** `git ls-files path list`.
- **Размер:** S.

### 5.14. `read/sed` (upgrade, без answers)

- **Сейчас:** `truncate_lines(300)`, hint.
- **Добавить в digest:** границы окна `{start,end}`, число строк, маркер
  «до EOF», omitted, следующее окно; chained `---;` — отдельные окна.
- **Golden:** `1,200p` / `1,$p` / `/pat/,/pat/` / EOF / missing (exit 2) —
  byte-for-byte обновление явным коммитом.
- **Размер:** S–M.

### 5.15. `search/grep`, `search/rg` (upgrade, без answers)

- **Сейчас:** группы + `truncate_lines(300)`.
- **Добавить в digest:** заголовок группы с числом совпадений, контекст
  `-A/-B/-C` с разделителями `--`, ANSI-strip (движок), cap + omitted.
- **Golden:** `-n` / `-A 3` / `-l` / `-c` / no-match (exit 1) / error
  (exit 2).
- **Размер:** M.

### 5.16. `read/cat`, `read/head`, `read/tail` (upgrade, без answers)

- **Добавить в digest:** окно, первые/последние строки, маркер усечения,
  следующее окно; `-n` сохраняет нумерацию; `tail -f` — исключить.
- **Golden:** small / large / binary / `-n` / missing.
- **Размер:** S.

### 5.17. `search/find`, `search/ls` (upgrade, без answers)

- **find:** digest с total/files/dirs, cap 200 + omitted, permission denied
  → `verdict: partial` (через errors), не пустой результат.
- **ls:** парсер `ls-la` для `-l`/`-la` в digest (dirs/files/links/hidden/
  bytes); для простого `ls` — имена + счётчики.
- **Golden:** `-name` / `-type` / `-maxdepth` / permission; plain / `-l` /
  `-la` / empty.
- **Размер:** M.

### 5.18. `git/diff`, `git/log` (upgrade, answers уже объявлены)

- **git/diff:** обработка `--stat` (counts по файлам), `--check` (items
  `<path>:<line> trailing whitespace`, verdict failed при exit 1), `-U0`;
  lockfile-блоки как сейчас.
- **git/log:** `-L A,B:FILE` — items с диапазоном; `--stat` — файлы в items.
- **Golden:** обычный / `--stat` / `--check` / `-U0` / binary; `--oneline` /
  `-L` / `--stat` / пусто.
- **Размер:** M.

### 5.19. `git/show` — исправление дефекта `REV:PATH` (A17)

- **Дефект:** `_history` для файловой формы не находит `commit`-строк и
  строит ответ `verdict: ok counts: commits=0 items: none`, который меньше
  digest и **заменяет окно файла** (6.20 нарушен).
- **Исправление:** content-delivery fallback (5.0): для `REV:PATH` digest
  остаётся, `applied: answer_kept_digest`, `state: applied`; ответ не
  строится. Отдельный golden на `rev:path`.
- **Размер:** S (в рамках P0).

## 6. Правки конституции, движка и документов

| Объект | Правка | Основание |
|---|---|---|
| `doc/constitution.md` 6.17 | Кодифицировать D4: перечислить content-delivery домены (`read/*`, `gh/api`, `search/*`, `git/grep`, `git/ls-files`) как единственное исключение `answers: none`; для остальных — обязательный `answers` | A1 |
| `doc/constitution.md` 6.24 | Уточнить: content-delivery инвокация (digest — основная форма) — не отказ; `skipped_no_answer` применяется, только когда ответ невозможен и digest не является формой ответа | A17 |
| `multi_cli/plugins/_answers.py` | Добавить `script_result` в `SLUGS` и строитель (counts lines/errors, items — строки ошибок) | A16 |
| `multi_cli/plugins/_engine.py` | Refuse-safe answers (6.27) и content-delivery fallback (6.24) | A17, A18 |
| `scripts/audit_plugins.py` | `ANSWER_EXEMPT` += `git/grep`, `git/ls-files`; проверять `answers` по доменам 6.18 | A4, A5 |
| `doc/state/06-plugin-catalog.md` | +13 строк новых плагинов, разделы script/sys; отметить D4-исключения | 6.8 |
| `doc/state/11-data-formats.md` | Описать `unwrap:cd/env/timeout/shell`, `refuse:<reason>`, `answer_kept_digest` | 6.12 |
| `tests/ratchet_known_plugins.json` | +13 имён | 6.8 |
| `tests/samples/` | +13 сэмплов с непустыми фактами во view/sidecar | ratchet |
| `tests/golden/manifests/*.json` | +13 файлов, ≥4 формы, `answers`/`expect_answer` (кроме exempt) | 6.25 |

## 7. Порядок реализации

| Этап | Что | Доказательство | Эффект |
|---|---|---|---|
| **P0** | wrapper-aware dispatch + refuse-safe + content-delivery fallback (5.0, 5.19) | 31.8% токенов — обёртки | существующие плагины матчатся на `cd … && …` |
| **P1** | `script/python-file`, `script/bash-file`, `script/pwsh-file`, `php` (5.1–5.4) | 6.4% токенов проектных скриптов | generic-ответ вместо полных чтений |
| **P2** | `test/unittest`, `git/grep`, `docker/exec`, `sys/wc`, `test/node-test`, `sys/ps`, `docker/compose`, `sys/diff`, `git/ls-files` (5.5–5.13) | 0.04–0.58% на семейство | точечные плагины по объёму |
| **P3** | digest-обогащение `read/*` и `search/*` (5.14–5.18) | 16.1 + 9.7 + 5.3 + 3.2 + 3.5% | окна/контекст/группировка без answer-only |
| **P4** | повторный замер | — | сравнение покрытия, `F`, `realized` |

Внутри P2 порядок — по токенам; `test/unittest` и `git/grep` уже есть в
реестре как tier-a/b, их реализация дешевле новых семей.

## 8. Чего не делать

- **Не делать плагины на `echo`, `cd`, `for`, `rm`, `cp`, `umask`, `sleep`** —
  тривиальный shell, pass-through/generic.
- **Не делать отдельный плагин на каждый проектный скрипт** — только
  generic-ответ (D10).
- **Не объявлять `answers` у `read/*` и `search/*`** — D4: answer-only
  обрежет содержимое; исключение — уже принятый `search/ls-la`.
- **Не ломать byte-for-byte golden**: любое изменение view/hint — новый
  golden явным коммитом через `scripts/gen_plugin_golden.py --update`.
- **Не ослаблять гейты**: `error_cases ≥ 0`, `audit_plugins --strict`,
  `audit_sufficiency --strict`, coverage 100%.
- **Не менять исполнение команды** при разворачивании обёрток (6.2/6.6).

## 9. Приёмка этапа

1. P0: обёртки `cd/env/timeout/bash -c` матчатся существующими плагинами;
   исполнение и exit не изменились; `row.argv` исходный; refuse-safe и
   content-delivery fallback покрыты тестами; регрессии нет.
2. P1: generic-ответ покрывает ≥80% вызовов `python3 <script>` на выборке;
   `audit_sufficiency --strict` = 0.
3. P2: каждый новый плагин — golden ≥4 форм, `answers`/`expect_answer`
   (кроме D4), сэмпл и запись в ratchet-реестре; `audit_plugins --strict` = 0,
   `audit_sufficiency --strict` = 0.
4. P3: digest `read/*`/`search/*` обогащён без ответов; ответ/окно
   самодостаточны; golden обновлён явными коммитами.
5. Итог: доля токенов, закрываемых плагинами (без обёрток), выросла;
   `F` и `realized` измерены на новом окне; `benchmark/kilo-command-coverage.md`
   обновлён.

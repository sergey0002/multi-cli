# minimax — план доработок: плагин отвечает на вопрос команды

Самодостаточный бэклог. Каждый пункт: **Сейчас / Как сделать / Приёмка**,
плюс файлы и функции. Основания:

- аудит реального использования — `planaudit_2.md` (296 вызовов, сутки, проект
  `multicall`);
- норматив — `doc/constitution.md` редакция 2: 1.2.1, 1.5, 4.4, 6.1, 6.8, 6.11,
  **6.17–6.26 (контракт ответа)**, **§8 (читаемость для слабых моделей)**;
- фактура по коду — `multi_cli/plugins/_engine.py`, `_dispatch.py`, `_manifest.py`,
  `multi_cli/rowview.py`, `multi_cli/exec.py`, `multi_cli/config.py`.

Формат плана — как в остальных файлах `doc/plan/*` (только нереализованное).

## 0. Задача в одном абзаце

Сейчас плагин **сжимает вывод**, а агент всё равно читает `stdout.path`
(196 полных чтений, 111 из них при всех `ok`, ~55% строк вообще без view).
Цель — перевернуть контракт: плагин обязан **ответить на вопрос, ради которого
команда запущена**, и ответ должен быть **стандартным, детерминированным и
достаточным**, чтобы чтение полного вывода не требовалось даже слабой модели.

Ключевые числа для приоритизации:

| Метрика | Сейчас | Цель |
|---|---:|---:|
| Доля строк с применимым плагином (`applied`) | ~30% | ≥ 60% |
| Доля строк без view (`skipped_not_smaller` + `raw_bypass`) | ~55% | ≤ 20% |
| Полные чтения spill на 100 вызовов | 66 | ≤ 10 |
| `view.bytes > source.bytes` | есть (2 из топ-12) | 0 |
| Реальная экономия (`baseline − emitted − reads`) | 17.5% | ≥ 40% |
| Батчи с `net_saved <= 0` | 48.5% | ≤ 15% |

---

## Фаза 1. Контракт ответа в движке (критично)

### 1.1. Ключи `answers` / `expect_answer` в схеме манифеста

**Сейчас:** `multi_cli/plugins/_manifest.py:_load_file` валидирует только `name`
и `match.argv_prefix` (строки 35–53); любые другие ключи молча игнорируются.
Ключа `answers` нет, `tests:` в манифесте проверяют только «expected подстрока
в выводе» (`test_ratchet.py::test_manifest_golden_tests`).

**Как сделать:**

- В `_load_file` добавить валидацию: `answers` обязателен и ∈ закрытый список
  (конституция 6.18); `expect_answer` обязателен в `tests:`.
- Невалидный `answers` → манифест не загружается **и** пишется запись в
  `cli-results/<day>/errors.log` (не молчаливый пропуск).
- `_resolve_extends` (`_manifest.py:66`) — `answers` наследуется от родителя,
  если не переопределён.
- Реестр `tests/ratchet_known_plugins.json` и `doc/state/06-plugin-catalog.md`
  пополняются колонкой `answers`.

**Приёмка:** манифест без `answers` не проходит `load_manifests`; тест
`tests/test_answer_contract.py::test_manifest_requires_answers` падает на
попытку зарегистрировать такой плагин; `verify_docs.py` сверяет список
`answers` с конституцией.

**Оценка:** M. **Риск:** сломает загрузку 51 существующего манифеста — вводить
вместе с миграцией (Фаза 1.8).

### 1.2. Декларативное извлечение элементов ответа

**Сейчас:** плагин описывается только lossy-операциями над строками
(`remove_lines`, `keep_lines`, `strip_lines_matching`, `group_by`, `head/tail`,
`state_machine`, `truncate_line_at`, `replace`, `on_empty`, `defaults`, `env`).
Извлекать «элементы с видом, местом и деталью» нечем; логика плагинов на
Python запрещена (конституция 6.1).

**Как сделать:** добавить в движок декларативный слой `answer_items`:

```yaml
answers: verdict_failures
answer:
  counts:
    - {name: passed, regex: "^=+ (\\d+) passed"}
    - {name: failed, regex: "^=+ (\\d+) failed"}
  items:
    - kind: fail
      regex: "^(FAILED|ERROR) (\\S+::\\S+)"
      location: "2"          # группа → path[:line]
      detail: "1"
  verdict:
    - {when: "counts.failed > 0", value: failed}
    - {when: "exit != 0", value: failed}
    - {default: ok}
```

- Реализация — в `_engine._process_inner` (`_engine.py:451`) отдельной стадией
  **после** `noise_filter`/`json_compact`, **до** расчёта `ratio` и gate
  (`_engine.py:790`).
- Все правила — regex + счётчики + порядок; никаких моделей (2.1).
- Порядок `item` — по важности (ошибки/падения первыми), затем по убыванию
  счётчика, при равенстве по `path` (6.20, детерминизм).
- Неизвестные группы/поля → элемент пропускается и фиксируется в
  `processing.applied` как `answer_item_skipped:<reason>` (5.5).

**Приёмка:** golden-тест на каждый `answers`; одинаковый вход даёт байт-в-байт
тот же `answer`-view (8.10); плагин не может добавить поля в row (6.10).

**Оценка:** L (ядро работы). **Риск:** regex-извлечение хрупко к формату
вывода разных версий инструментов — нужны golden-сэмплы на каждый вариант.

### 1.3. Канонический формат `view.format: answer`

**Сейчас:** `_write_view` (`_engine.py:154`) пишет `text` как есть, `fmt` ∈
`lines|json|tree` (`_engine.py:815`), формат берётся из `manifest.view.format`.

**Как сделать:**

- Новый `fmt = "answer"`; текст собирается генератором с фиксированным порядком
  ключей: `verdict`, `counts`, `items`, `item`×N, `omitted`, `where`.
- Ключи присутствуют **всегда**; нет данных → `counts: none`, `items: none`
  (6.21).
- Лимиты из конфига: `answer.max_items` (20), `answer.max_lines` (40),
  `answer.max_value_len` (120), `answer.max_line_len` (200); усечение →
  `omitted: N`.
- `where:` — `full=<stdout.path> errors=<errors.file> view=<view.path>`; пути в
  том же виде, что `path` в row (8.7).
- Значения — ASCII English (8.4); `item` самодостаточен: `kind location detail`
  (8.8).

**Приёмка:** `view.format == "answer"` в полном row; парсер-тест разбирает view
без знания плагина; `len(view) <= answer.max_lines`; строка ≤ 200 символов.

**Оценка:** M.

### 1.4. `verdict` — закрытое перечисление и правила вывода

**Сейчас:** `status`/`exit` есть, но «вердикт по смыслу» не вычисляется:
агент сам решает, что значит «exit 0 + `| tail`» (в аудите был случай, когда
тест упал, а exit 0 из-за пайпа).

**Как сделать:** `verdict ∈ ok|failed|empty|partial|unknown` (6.19):

- `failed` — `status != ok`, `exit != 0`, `timeout`, `expect_failed`, либо
  счётчик ошибок > 0;
- `empty` — команда отработала, значимого вывода нет (`bytes == 0` или все
  строки отфильтрованы);
- `partial` — `output_incomplete`, `source_error`, `filter_error`,
  `sidecar_error`, `skipped_*`;
- `unknown` — правила не сработали (не пропуск ключа!);
- `ok` — иначе.

Правила объявляются в манифесте (`answer.verdict`) и имеют дефолт по домену.

**Приёмка:** `verdict` присутствует всегда; при `exit 0` из-за пайпа и наличии
строк `FAILED` вердикт `failed` (регрессионный тест на кейс из аудита).

**Оценка:** M.

### 1.5. Бюджет ответа: gate по байтам, отказ от `ratio_gate` для answer

**Сейчас:** gate (`_engine.py:790–798`) считает `ratio = len(text)/orig_bytes` и
при `ratio >= ratio_gate (0.9)` ставит `skipped_not_smaller`. Обходы: `filt`,
`cap_errors`, `hit` (safe-list), `unsafe_source`, `lossless`,
`row["_explicit_view"]`, а также `always_view` у части плагинов. Именно через
эти обходы получаются view **больше источника** (`grep.stdout` 11 819 B →
`grep.view` 14 674 B; `d4.stdout` 5 958 B → `d4.view` 7 784 B).

**Как сделать:**

- Для `format: answer` — `ratio_gate` не применяется (6.23); публикуется всегда,
  если ответ построен.
- Жёсткое правило: `view.bytes <= source.bytes`; нарушение → view не
  публикуется, `state = skipped_not_smaller`, запись в журнал как дефект
  плагина (5.5).
- Существующий `always_view` (git/status, search/grep, test/*) переводится на
  явный флаг манифеста `allow_larger_view: true` с обязательным обоснованием в
  `doc/state/06-plugin-catalog.md`; без флага view больше источника запрещён.
- Проверить, что `_errors_section` (`_engine.py:760`) не раздувает answer-view:
  для `format: answer` секция не дописывается, ошибки живут в `errors.file` и в
  `counts`.

**Приёмка:** 0 случаев `view.bytes > source.bytes` на всём каталоге плагинов
(тест по всем golden-сэмплам); `answer`-view публикуется при `ratio` 0.95+.

**Оценка:** M. **Риск:** `git/status` и `search/grep` намеренно делают
«группированный список длиннее» — для них нужен явный флаг, а не молчаливый
обход.

### 1.6. Состояние `skipped_no_answer`

**Сейчас:** `state` — закрытый список без этого значения (4.4); при
невозможности построить ответ плагин молча уходит в `skipped_not_smaller` или
`applied` с неполным view.

**Как сделать:** если `answers` объявлен, но элементы/счётчики не извлечены —
`state = skipped_no_answer`, view не публикуется, `hint` строки содержит самый
дешёвый следующий шаг (`--filter`, `--detail preview`, `--read` окно) с
размерами в байтах (6.24, 8.11). `skipped_no_answer` — не-дефолтное состояние,
поэтому `hint` не скрывается проекцией (4.19.2).

**Приёмка:** строка с `skipped_no_answer` всегда имеет непустой `hint` и
`view == null`; в `row.drop` состояние не попадает в список скрываемых.

**Оценка:** S.

### 1.7. Проекция row: ответ должен быть виден

**Сейчас:** `multi_cli/rowview.py` (`_shape_row`, строки 193–292) скрывает
`view.format`, `view.plugin`, `view.applied`, `processing.plugin`,
`processing.state@applied|skipped_not_smaller`; `keep_line_counts: false`
убирает `lines`; `inline_max_bytes: 200` инлайнит только очень короткие каналы.

**Как сделать:**

- Для `view.format == "answer"` — не скрывать `view.format` (слабая модель должна
  знать, что это структурированный ответ), а сам `answer`-view инлайнить
  целиком при `bytes <= answer.inline_max_bytes` (по умолчанию 2000) — это и есть
  «ответ без чтения файла».
- Не скрывать `processing.state` для `skipped_no_answer`.
- Зафиксировать порядок ключей row (8.1) в `_shape_row`/`emit`: `id`, `status`,
  `exit`, `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `processing`,
  `hint`; новые поля — только в конец.
- `stdout.bytes` и `view.bytes` всегда публикуются (8.11) — сейчас `bytes`
  сохраняются, но при инлайне канала заменяются на `{"text": …}`; для
  `answer`-view сохранять `bytes` рядом с `text`.

**Приёмка:** тест `tests/test_rowview.py` на порядок ключей и на видимость
`answer`-view; `row.compact=false` не меняет состав полей ответа.

**Оценка:** M.

### 1.8. Миграция 51 манифеста

**Как сделать:** по доменам, сверху вниз по частоте использования
(глаголы за сутки: `python3` 191, `grep` 86, `git` 79, `sed` 73, `ls` 51):
`test/*` → `git/*` → `search/*` → `read/*` → `lint/*` → `build_ops`/`pkg` →
`docker`/`gh`. На каждый плагин: `answers`, `answer.counts`, `answer.items`,
`answer.verdict`, `expect_answer` в golden-тесте.

**Приёмка:** `tests/test_ratchet.py` зелёный; каждый плагин имеет
`expect_answer`; `benchmark` показывает рост `applied` и падение полных чтений.

**Оценка:** L (механическая, но объёмная).

### 1.9. Pass-through: одна позиция и короткий вывод → оригинал inline

**Сейчас:** 40% пачек — одна позиция (119 из 296), средний вывод 918 симв.;
48.5% батчей с `net_saved <= 0`. Обёртка добавляет ~100–220 токенов на позицию
(`id`, `status`, пути каналов, `processing`, `hint`), и для короткого вывода это
чистый убыток. `rowview` умеет инлайнить канал только при
`inline_max_bytes: 200` и `inline_only_when_detail_meta: true`
(`rowview.py:22–79`, `_shape_row` строки 193–292).

**Как сделать:**

- Триггер — детерминированный, все условия одновременно:
  `total == 1`; `stdout.bytes <= passthrough.max_bytes` (по умолчанию 1500 B
  ≈ 375 токенов); нет `--filter`; `detail == meta`; канал не бинарный; нет
  `source_error`.
- Публикуется: `stdout: {text, bytes}` inline + `id`, `status`, `exit` (если
  ≠ 0); `view` не создаётся; **spill сохраняется** — оригинал достижим по
  `path`/`--expand`, дедуп и целостность не меняются (2.4, 3.5).
- Текст проходит только безопасные стадии: `ansi_strip` + `_safe_list` /
  нейтрализация маркеров агентов (6.14). Никаких lossy-стадий,
  `truncate_line` не применяется. Если `bytes > max_bytes` — условие не
  выполняется; если усечение всё же случилось — явный маркер
  `… [omitted N bytes]` (4.6).
- `processing.state = passthrough_inline` (новое значение, 4.4); `hint` пустой,
  кроме случая усечения: подсказка не нужна, читать нечего (4.19.2).
- stderr — по конфигу (`tail_lines_error`), полный stderr не инлайнится.
- Метрики: `kind=row` с `state=passthrough_inline`; `tokens_emitted` считается
  по фактическому inline; `net_saved` может быть ≈ 0 или отрицательным — это
  честно и не завышается (5.5).
- Конфиг: `passthrough: {enabled: true, max_bytes: 1500, single_position_only:
  true, keep_spill: true, ansi: true, safe_list: true}`; пороги в конфиге, не в
  аргументах (4.6).
- Сочетаемость: `--raw` и `--lossless` — pass-through применяется (это и есть
  оригинал); `--detail preview|full` — не применяется (свой режим);
  `--expect`/`--require`/`--stop-on-error` работают как обычно.
- Ограничение 2.6: inline **не** маскирует секреты — как `--detail full`;
  формулировки «безопасно» запрещены.

**Приёмка:** одиночная короткая команда возвращает оригинал в row без чтения
файла; `--expand ID` по-прежнему отдаёт побайтный оригинал; маркеры агентов
нейтрализованы; для таких пачек `net_saved ≈ 0`, а не отрицательный; тесты на
триггер, усечение, `--filter`, `detail != meta`, бинарный канал, `source_error`.

**Оценка:** S–M. **Эффект:** снимает ~половину убыточных батчей и убирает
стоимость обёртки у 119 одиночных пачек; частично закрывает 4.2.

**Зависимость:** требует поправки конституции (3.1, 4.6, 4.19) — новое правило
4.20 и состояние `passthrough_inline` в 4.4.

---

## Фаза 2. Диспетчер и команды (высокий эффект, малый объём)

### 2.1. Нормализация команды перед матчем

**Сейчас:** `_dispatch.match_manifest` (`_dispatch.py:72`) берёт
`tokenize(cmd.strip())` и сравнивает первые N токенов. `LOG=…; ls`,
`PYTHONPATH=$PWD python3 -m pytest`, `cd X && git status`, `env FOO=1 git …`,
`time …`, `sudo …` **не попадают в свой плагин** → generic (за сутки ≥ 30
вызовов).

**Как сделать:** в `normalize_tokens`/`match_manifest` срезать ведущие
`VAR=VAL`-присваивания, `env`, `time`, `command`, `sudo`, `cd DIR &&`, `nohup`
и матчить первый «настоящий» глагол; путь-префикс уже нормализуется. Rewrite
при этом **не** выполняется (6.6) — только матчинг. Факт нормализации —
в `processing.applied` как `match_normalized:<reason>`.

**Приёмка:** `PYTHONPATH=$PWD python3 -m pytest` → `test/pytest-module`;
`LOG=x; ls -la` → `search/ls`; таблица кейсов в тесте.

**Оценка:** S.

### 2.2. Детектор составных команд и пайпов

**Сейчас:** `git status && git diff --stat && git log` матчится как
`git/status`; остальные части не обрабатываются. `cmd | tail -20` (53% вызовов)
отключает плагины и обрезает spill; `2>&1` (32%) смешивает каналы. Молча.

**Как сделать:**

- В `_process_inner` до матчинга определить `compound` (`&&`, `||`, `;`) и
  `pipeline` (`|` вне кавычек; токенизатор уже quote-aware).
- `compound` → плагин не применяется к команде целиком: `state =
  skipped_rewrite:compound` (6.6) + `hint`: «split into separate --cmd
  positions; use --require/--stop-on-error».
- `pipeline` с `tail/head` → `hint`: «drop the pipe: full output goes to spill;
  narrow with --filter or view», `processing.applied` = `pipeline_detected`.
- `2>&1` → `hint` про раздельные каналы.

**Приёмка:** составная команда не получает view «как будто это один
инструмент»; пайп с `tail` даёт явный hint; тесты на каждый случай.

**Оценка:** S–M.

### 2.3. Подсказки: один язык, одна строка, цена альтернативы

**Сейчас:** `multi_cli/hints.yml` и `hint:` манифестов смешивают русский и
английский; подсказка `re-run: pytest -k <name>; full: stdout.path` (30
показов) прямо ведёт к полному чтению; `ok N/N. Do NOT read stdout…` (58
показов) игнорируется, потому что не называет альтернативу и цену.

**Как сделать:**

- Все тексты `hints.yml` и манифестов — ASCII English, одна строка, ≤ 200
  символов (8.4, 8.3).
- Шаблон: `<факт> → <самый дешёвый шаг> → <цена в байтах>`; запрещены
  директивы и обещания безопасности (4.10–4.18, 8.9).
- Убрать `full: stdout.path` из pytest-хинта; заменить на `--tb=short`,
  `pytest -k`, `--filter '|FAILED|ERROR'`.
- Добавить подсказки на: `skipped_no_answer`, `skipped_not_smaller` (с
  указанием `--filter`/окна), повторное чтение (2.4), убыточную пачку
  (`net_saved < 0`), анти-паттерны команды (2.2).
- Подсказка не дублирует поля: цена берётся из `stdout.bytes`/`view.bytes`
  (8.11).

**Приёмка:** `tests/test_hints.py` — один язык, длина, отсутствие директив;
golden-сэмплы подсказок на каждый `state`.

**Оценка:** M.

### 2.4. Ledger прочитанных spill-путей

**Сейчас:** повторные чтения одного файла проходят без сигнала (21 событие,
~15.9k токенов; `d1.stdout` прочитан 3 раза).

**Как сделать:** при `--expand ID` и при `--read` по пути внутри
`cli-results/` писать запись в `cli-results/<day>/_reads.jsonl`
(`{ts, id, path, channel, bytes}`); при следующем обращении к тому же `path`
добавлять в `hint`: «already read N times, ≈X tok; take another window».
Хранилище — только spill-каталог (2.3, 2.9).

**Приёмка:** повторное чтение того же пути даёт подсказку; ledger не растёт
быстрее `keep_days`.

**Оценка:** S–M.

---

## Фаза 3. Плагины (по измеренным глаголам)

### 3.1. `python/script`

**Сейчас:** `python3` — 191 глагол за сутки; покрыт только `python3 -m pytest`.
`python3 - <<EOF`, `python3 -c`, `python3 script.py` → generic
(`skipped_not_smaller`).

**Как сделать:** `answers: script_result`; `counts: lines`; `items` — только
строки `Traceback`/`Error`/`Exception`/`error:` с `kind=error`; `verdict` по
`exit` + наличию `Traceback`. Тесты на: чистый stdout, traceback, пустой вывод,
non-zero exit.

**Приёмка:** heredoc-скрипт даёт `answer`-view с `verdict` и списком ошибок;
полный stdout не требуется.

### 3.2. `git/*` — недостающие подкоманды

**Сейчас:** 12 манифестов (`add, blame, branch, commit, diff, log, push, remote,
show, stash, status` + `_parent`). Нет: `rev-parse`, `ls-files`, `worktree`,
`tag`, `fetch`, `pull`, `checkout`, `restore`, `clean`, `reflog`, `describe`,
`shortlog`, `config`, `cherry-pick`, `submodule`.

**Как сделать:** `answers: change_set` / `history` / `inventory` по таблице
6.18; для `rev-parse`/`describe` — `inventory` с `items: name=value`.

**Приёмка:** каждая подкоманда имеет манифест, golden-тест и `expect_answer`;
ratchet-реестр обновлён.

### 3.3. `sys/*` — диагностика окружения

**Сейчас:** `wc`, `du`, `df`, `ps`, `env`, `date`, `uname`, `free`, `nproc` —
generic. В аудите: `wc` 8, `ps` 1, `env` 2, `date` 1.

**Как сделать:** `answers: inventory`, `items: name=value`, компактная строка
вместо простыни.

### 3.4. `pkg/*` и `test/*`, `lint/*`, `build/*`

**Сейчас:** `pip list/show/freeze`, `uv`, `poetry`, `coverage`, `vitest`,
`unittest`, `tox`, `pylint`, `flake8`, `shellcheck`, `black --check`,
`phpstan`, `make`, `cmake`, `gradle`, `mvn` — не покрыты.

**Как сделать:** `verdict_failures` для тестов/линтеров/сборок (sidecar
обязателен, 6.13), `inventory` для списков пакетов.

### 3.5. Починить `read/*`, `search/ls`, `search/find`

**Сейчас:** `read/sed` — 55 строк `skipped_not_smaller` (applied 4),
`search/ls` — 46 (applied 0), `read/cat` — 18 (applied 1), `search/find` — 16,
`read/head` — 9. Причина: превью head/tail не даёт экономии ≥ 10% на коротких
выводах, а `preview_min_lines` (100–150) не срабатывает.

**Как сделать:** для коротких выводов плагин обязан публиковать **компактную
строку ответа** вместо превью: `verdict`, `counts: lines=<n>`,
`where: full=<path>`, и готовый следующий шаг
(`--read 'id=x :: path +<next> 100'`) — это меньше исходника и отвечает на
вопрос «что в файле и как получить нужный кусок».

**Приёмка:** `read/sed`, `read/cat`, `read/head`, `search/ls`, `search/find`
имеют `applied` ≥ 80% на golden-сэмплах; полные чтения `.stdout` для них
прекращаются.

**Оценка:** M. **Эффект:** прямо бьёт по 119 одиночным пачкам и 196 чтениям.

### 3.6. `search/*` — counts-first как ответ

**Сейчас:** `search/grep`/`rg` публикуют дерево/группы; `preserve_matches`
заставляет sidecar хранить **все** critical-строки (комментарий в
`_engine.py:169`), из-за чего `.view` может быть больше источника.

**Как сделать:** `answers: locations`; `counts: files=<n> hits=<n>`;
`items: hit <path>:<line> <detail≤120>`; `omitted` + `where: full=<matches_file>`.
Sidecar оставить для critical-строк, но не дописывать его в view.

**Приёмка:** view ≤ источника; `counts` всегда присутствуют; `multi-search`
даёт тот же формат ответа.

---

## Фаза 4. Поведение агента и метрики

### 4.1. Расширить `benchmark/multicli_usage_report.py`

**Сейчас:** отчёт считает `realized = net_saved × no_full_read_rate` — верхняя
оценка, не вычитающая стоимость чтений.

**Как сделать** добавить:

- `true_saving = baseline − (emitted + bytes_read/4)` — честная экономия;
- `duplicate_read_bytes`, `duplicate_reads`;
- `negative_batches` (доля `net_saved <= 0`), `median_savings_ratio`;
- `unjustified_full_reads` (полное чтение при всех `ok`);
- `view_bigger_than_source` (счётчик дефекта 1.5);
- `plugin_applied_rate`, `raw_bypass_rate`, `skipped_not_smaller_rate`;
- `flag_usage` (`--read/--filter/--expand/--detail/--raw/--row/multi-search`);
- `shell_pretruncation_rate` (`| tail|head`, `2>&1`, редиректы);
- `answer_coverage` — доля строк с `view.format == "answer"`.

**Приёмка:** отчёт содержит все поля; `true_saving` воспроизводится вручную по
JSONL; регрессионный тест на синтетической выборке.

**Оценка:** M.

### 4.2. Гейт «не оборачивай мелочь»

**Сейчас:** 48.5% батчей с `net_saved <= 0`; 40% пачек — одна позиция; обёртка
стоит ~100–220 токенов на позицию.

**Как сделать:** в `_meta` публиковать `net_saved` (и `gain`) **всегда** (сейчас
`--gain` — 2.7% использований); при `net_saved < 0` — подсказка «batch cost
{emitted} tok > raw output {baseline} tok». Опционально: предупреждение
**до** запуска, если пачка из одной позиции и команда в allowlist «мелких»
(`ls`, `wc`, `git status`, `echo`, `date`) — но без блокировки (3.4, 2.2).

**Приёмка:** отрицательные пачки видны агенту в том же выводе; доля
отрицательных батчей падает при неизменной нагрузке.

**Оценка:** S.

### 4.3. Правила в SKILL/AGENTS (поведение, не код)

Уже описано в `planaudit_2.md` §7 и в `references/efficiency.md`. В рамках
плана — зафиксировать как зависимость: без запрета `read`/`cat` по
`cli-results/**` и без правила «сначала `answer`-view, потом окно» эффект Фазы 1
ограничен.

---

## Фаза 5. Документация, тесты, релиз

### 5.1. `doc/state/*` и внешние документы

- `05-plugin-engine.md` — стадия `answer`, ключи манифеста, состояния, gate;
- `06-plugin-catalog.md` — колонки `answers`, `allow_larger_view`;
- `11-data-formats.md` — `view.format: answer`, `state: skipped_no_answer`,
  формат `answer`-view, `answer_items`;
- `02-cli-config.md` — ключи `answer.*`; **и починить текущий дрейф**:
  `verify_docs.py` падает на `info_messages`, `raw`, `tail_lines_threshold`
  (в `DEFAULT_CONFIG` 30 ключей, в таблице 27);
- `README.md`, `start.mdc`, `CHANGELOG.md`, версия в
  `multi_cli/__init__.py`/`pyproject.toml` (5.2).

### 5.2. Тесты

- `tests/test_answer_contract.py` — обязательность `answers`/`expect_answer`,
  формат `answer`-view, лимиты, детерминизм, `verdict`, `skipped_no_answer`;
- `tests/test_dispatch_normalization.py` — env-префиксы, `cd &&`, составные
  команды, пайпы (2.1, 2.2);
- `tests/test_view_budget.py` — `view.bytes <= source.bytes` для всех
  golden-сэмплов каталога;
- обновление `tests/ratchet_known_plugins.json` и `test_ratchet.py`;
- `tests/test_rowview.py` — порядок ключей, видимость `answer`-view;
- `tests/test_hints.py` — один язык, длина, отсутствие директив;
- `tests/test_integrity_regressions.py` — регрессии на critical-строки
  (2.5): ответ не должен терять ошибки.

### 5.3. Релизный гейт

```bash
PYTHONPATH=$PWD python3 -m pytest -q            # 100% statements + branches
PYTHONPATH=$PWD python3 doc/state/verify_docs.py # DOC VERIFY: OK
python3 scripts/audit_ratchet.py
python3 benchmark/multicli_usage_report.py --quiet
```

Дополнительно: `benchmark` должен показать `true_saving` ≥ 40% и
`unjustified_full_reads` ≤ 10% на повторном срезе.

---

## Очерёдность

| Шаг | Пункт | Оценка | Эффект |
|---|---|---|---|
| 1 | 2.1 нормализация матчинга | S | +30 вызовов в свои плагины |
| 1.5 | 1.9 pass-through одиночной короткой команды | S–M | убирает убыток у 119 одиночных пачек |
| 2 | 2.2 детектор пайпов/составных | S–M | перестаёт молча терять экономию (53% вызовов) |
| 3 | 1.5 байтовый gate + `allow_larger_view` | M | 0 view больше источника |
| 4 | 1.1–1.4, 1.6 контракт ответа в движке | L | база для всего остального |
| 5 | 1.7 проекция row | M | ответ виден без чтения файла |
| 6 | 3.5 `read/*` + `search/ls/find` | M | удар по 196 чтениям и 119 одиночным пачкам |
| 7 | 1.8 миграция манифестов | L | рост `applied` |
| 8 | 2.3 подсказки (один язык, цена) | M | поведение слабых моделей |
| 9 | 2.4 ledger чтений | S–M | −15.9k токенов/сутки |
| 10 | 4.1 метрики отчёта | M | измеримость |
| 11 | 3.1–3.4 новые плагины | L | покрытие глаголов |
| 12 | 5.1–5.3 документы, тесты, релиз | M | приёмка |

## Риски

1. **Потеря фактов в ответе.** `answer`-view — производный артефакт; critical-
   строки обязаны остаться в view или в `<id>.errors` (2.5, 6.22). Регрессия
   ловится `tests/test_integrity_regressions.py` и `fact_recall.py`.
2. **Хрупкость regex-извлечения** к версиям инструментов — нужны golden-сэмплы
   на варианты формата (`pytest`, `jest`, `go test`, `cargo test`).
3. **`always_view` как обход бюджета** — переводить на явный
   `allow_larger_view`, иначе дефект «view > source» сохранится.
4. **Совместимость.** Новые `view.format` и `state` — расширение закрытых
   перечислений (4.4): только вместе с документацией и тестами.
5. **Объём миграции** 51 манифеста — дробить по доменам, каждый PR проверяется
   `audit_ratchet.py`.
6. **Слабые модели и `omitted`.** Усечение ответа должно быть явным
   (`omitted: N` + `where: full=…`), иначе агент решит, что данных нет.

## Чего не делаем

- Никаких моделей, эмбеддингов, AST/LSP, внешних API (2.1, 2.8).
- Никакой логики плагинов на Python в обход движка (6.1).
- Никакого rewrite команд: только матчинг, детект и подсказки (2.2, 6.6).
- Никакой записи вне spill и никакой «песочницы»/redaction (2.3, 2.6).
- Не блокируем запуск «мелких» пачек — только сигнализируем (3.4).

# 22. Укрепление плагинов: контракт ответа, ссылки на вывод, покрытие

**Статус:** план · **Дата:** 2026-12-10 · **Зависимости:**
[аудит 2026-12-10](../audit/2026-12-10-plugins.md),
[план 20](20-plugin-tools.md), [план 21](21-plugin-implementation.md),
конституция 6.17–6.37.
**Граница:** только существующие 50 встроенных плагинов и слой вывода. Новые
плагины из ассортимента v0 (`test/vitest`, `test/npm-test`, `git/reflog` и др.) —
отдельный план после этого.

## 0. Что требует исправления (из аудита)

| # | Проблема | Правило | Масштаб |
|---|---|---|---|
| F1 | `answers` не объявлен ни одним плагином; `doc.answer()` не используется | 6.17, 6.25, §7 | 50/50 |
| F2 | Закрытый список `answers` не покрывает `git/branch`, `git/remote`, `git/push`, `git/commit`; `build/curl` и `pkg/npm-ls` формально не «падения» | 6.18 | 6 плагинов |
| F3 | Pass-through 4.20 не реализован: одиночная короткая команда отдаёт путь вместо inline-текста | 4.20, 6.37 | слой вывода |
| F4 | 12 плагинов рекламируют `stdout.path` в `hint`; у 11 нет `hint_ok`; `_meta.hint` всегда упоминает путь | 6.37 | 12 плагинов + `_meta` |
| F5 | `caption` отсутствует у всех | 6.35 | 50/50 |
| F6 | Golden — 1 форма на плагин, нет матрицы успех/провал/пусто/большой вывод | 6.33 | 48 плагинов |
| F7 | `on_empty` явно не задан у 49 (default `warn`) | 6.34 | 49/50 |
| F8 | `handles_failure` не задан у test/lint/build/pkg; атрибут `tests` отсутствует (golden внешний) | 6.25, 6.13 | 22 + 50 |
| F9 | Остался golden `git/_parent.json` с 0 кейсов | — | 1 файл |

## 1. Принципы

1. **Конституция primero:** каждое изменение поведения — с правкой 6.17–6.37,
   `doc/state/11-data-formats.md` и golden.
2. **Ссылка на вывод — только по необходимости (6.37):** если ответ
   самодостаточен, compact-вывод и подсказки не содержат `stdout.path`/
   `view.path`. Внутренний row хранит канал целиком (4.5); `--expand` и
   `--detail full` продолжают работать.
3. **Byte-for-byte golden:** любое изменение view/hint фиксируется новым golden
   явным коммитом; тихих изменений нет.
4. **Ответ самодостаточен (6.17):** answer-view отвечает на вопрос команды без
   чтения `stdout.path`; если ответ невозможен — `skipped_no_answer` + дешёвый
   способ получить данные (6.24).
5. **Один источник правды:** `scripts/audit_plugins.py` — воспроизводимый
   аудит; после P2 включается `--strict` в приёмку.

## 2. Фазы

### P0 — Ссылка на вывод (высший приоритет, виден агенту)

**P0.1. Pass-through 4.20.** В `multi_cli/exec.py` перед проекцией: если
`len(results) == 1`, `stdout.bytes <= passthrough.max_bytes` (default 1500),
нет `--filter`, `detail == meta`, канал не бинарный и нет `source_error` —
публиковать исходный stdout inline (`stdout: {text, bytes}`), не создавать
`view`, `processing.state = passthrough_inline`, `hint` пустой (кроме случая
усечения). Spill сохраняется как обычно.

*Файлы:* `multi_cli/exec.py`, `multi_cli/rowview.py`, `multi_cli/config.py`
(ключ `passthrough.max_bytes`), `doc/state/02-cli-config.md`,
`doc/state/03-exec.md`.
*Тесты:* одиночная команда 294 байта → `stdout.text`, нет `view`; 1500/1501
байт — граница; `--filter`/`--detail full`/`source_error` отключают;
`--expand` продолжает читать spill.
*Приёмка:* `multi-exec --cmd 'id=ls :: ls doc/state'` отдаёт текст, не путь.

**P0.2. `_meta.hint` без лишней ссылки.** Убрать из `exec.hint_success`
безусловное «Full out only if needed: stdout.path per id.»; добавлять
`view_file`-подсказку только если в пачке есть строка без inline-текста и без
полного view (или с усечением/ошибкой). `hint_partial`/`hint_all_failed`
оставляют пути — там читать необходимо.

*Файлы:* `multi_cli/hints.json`, `multi_cli/exec.py`.
*Тесты:* все строки с inline/view → в `_meta.hint` нет `stdout.path`; есть
строка только с путем → подсказка добавляется; падение → `view_file` остаётся.

**P0.3. Подсказки плагинов.** Для 12 плагинов с `stdout.path` в `hint`:
- если путь нужен только при провале — добавить `hint_ok` без пути (пример:
  `lint/*`, `test/*` уже так делают);
- если путь не нужен никогда — убрать из `hint`;
- если нужен всегда (редко) — оставить и зафиксировать в аудите как
  исключение с обоснованием.

Список: `build/curl`, `build/docker-build`, `build/npm-i`, `build/npm-install`,
`gh/run-view`, `git/diff`, `read/cat`, `read/head`, `read/nl`, `read/sed`,
`test/pytest`, `test/pytest-module` (у двух последних `hint_ok` уже есть).
*Файлы:* 12 `plugin.py`, golden (hint проверяется байт-в-байт).
*Приёмка:* `python3 scripts/audit_plugins.py` → `6.37 hint-link` = 0 (или
только документированные исключения).

**P0.4. Inline-бюджет пачки.** Замерить распределение размеров stdout в
бенчмарке; решить, поднимать ли `row.inline_max_bytes` с 200 до 600–800,
чтобы маленькие строки в пачке не превращались в ссылки. Если поднимать —
обновить 4.6/4.19 и тесты; если нет — зафиксировать, что одиночные команды
закрыты 4.20, а пачки остаются metadata-only.
*Приёмка:* решение записано в плане/CHANGELOG; тесты порогов зелёные.

### P1 — Метаданные и гигиена

**P1.1. `caption` для всех 50.** ASCII English, ≤80 символов, без директив,
описывает, что делает digest (например, `git status grouped by XY code`).
Значения — в классах; аудит 6.35 → 0 предупреждений.
**P1.2. Удалить `tests/golden/manifests/git__parent.json`** (0 кейсов,
мёртвый артефакт конвертации).
**P1.3. Согласовать 6.25 с внешним golden.** either: (а) формулировка
«golden-файл или атрибут `tests`» + аудит проверяет файл; (б) вернуть
`tests` в классы. Выбрать (а): меньше дублирования, внешний golden уже
работает. Обновить 6.25 и `doc/state/11-data-formats.md`.
*Приёмка:* `audit_plugins.py` — 0 ошибок по 6.35, 6.25; `verify_docs` зелёный.

### P2 — Контракт ответа (ядро)

**P2.1. Правка 6.18.** Расширить закрытый список так, чтобы каждый плагин
имел осмысленный `answers`:

| Slug | Плагины | Обязательные ключи |
|---|---|---|
| `verdict_failures` | `test/*`, `lint/*`, `build/*`, `pkg/*` | `verdict`, `counts`, `items` (падения), `where` |
| `change_set` | `git/status`, `git/diff`, `git/add`, `git/stash` | `verdict`, `counts`, `items`, `where` |
| `history` | `git/log`, `git/show`, `git/blame` | `verdict`, `counts`, `items`, `where` |
| `ref_list` (новый) | `git/branch`, `git/remote` | `verdict`, `counts`, `items`, `where` |
| `push_result` (новый) | `git/push` | `verdict`, `counts`, `items`, `where` |
| `commit_result` (новый) | `git/commit` | `verdict`, `counts`, `items`, `where` |
| `locations` | `search/*`, `read/*` | `verdict`, `counts`, `items`, `where` |
| `inventory` | `docker/*`, `gh/*`, `pkg/npm-ls` | `verdict`, `counts`, `items`, `where` |
| `http_result` (новый) | `build/curl` | `verdict`, `counts`, `items`, `where` |
| `script_result` | generic | `verdict`, `counts`, `items`, `where` |

Правка — только вместе с конституцией, `11-data-formats.md` и тестами (6.18).
**P2.2. Реализация `doc.answer()` по доменам** (порядок — по ценности):
1. `test/*`, `lint/*`, `build/*`, `pkg/*` → `verdict_failures`: распарсить
   итоговую строку (`N passed`, `N failed`, `error`), собрать падения в
   `items`, `where` — на spill только при усечении.
2. `git/status`, `git/diff`, `git/add`, `git/stash` → `change_set`: counts по
   XY/kind, `items` — изменённые пути.
3. `git/log`, `git/show`, `git/blame` → `history`: counts + `<sha> <subject>`.
4. `search/*`, `read/*` → `locations`: counts + `path:line` (с `omitted`).
5. `docker/*`, `gh/*`, `pkg/npm-ls` → `inventory`; `git/branch`/`git/remote` →
   `ref_list`; `git/push`/`git/commit` → соответствующие slug; `build/curl` →
   `http_result`.
   Если ответ построить нельзя — `skipped_no_answer` + hint (6.24), digest не
   публиковать.
**P2.3. Golden + `expect_answer`.** В каждый golden-кейс добавить `answers` и
`expect_answer` (ключи/значения, которые обязаны быть в view). Добавить
answer-кейсы: успех, провал, пусто. Тест «достаточности ответа»: ответ
извлекается из view без чтения `stdout`.
**P2.4. Аудит strict.** `scripts/audit_plugins.py --strict` — 0 ошибок по
6.17/6.19/6.25; включить в приёмку (§7 конституции).
*Приёмка:* все 50 объявляют `answers`; каждый golden-кейс содержит
`expect_answer`; answer-view ≤ source (6.23); ни один answer не требует
`stdout.path`.

### P3 — Матрица golden

**P3.1. ≥4 формы на плагин:** успех; провал (если применим); пустой вывод;
большой/усечённый вывод; вариант формата (`--porcelain` vs `--short`,
JSON vs текст). Для `read/*` — окно и конец файла; для `search/*` —
однозначный/неоднозначный формат.
**P3.2. Ratchet-сэмплы** для новых кейсов; обновить
`benchmark/16-ratchet-inventory.md`.
*Приёмка:* `6.33 golden` = 0 предупреждений; покрытие 100%; экономия на
ошибочных кейсах ≥ 0 (E4).

### P4 — Политики

**P4.1. `on_empty` явно для каждого плагина.** Таблица решений:
- `message` — `git/add` (уже), `git/commit` (после успешного commit stdout
  часто пуст), `pkg/pip-install`/`pip3-install` при тихой установке;
- `ok` — команды, где пустой вывод и есть успех (например, `npm install` с
  `--loglevel=error`, `prettier --check` без изменений);
- `warn` (default) — оставить только там, где пустой вывод действительно
  подозрителен;
- `error` — не использовать без отдельного решения (меняет verdict).
**P4.2. `handles_failure` по доменам.** Проверить, дублирует ли critical
recovery строки, которые уже в digest: для `test/*`/`lint/*` после
`cut_from_marker` — likely `True`; для `build/*`/`pkg/*` — по фикстурам.
Решение зафиксировать таблицей и тестом «failure retention».
**P4.3. `streams`.** Проверить, какие инструменты пишут диагностику в stderr
(`cargo`, `clippy`, `npm`), и выставить `streams="both"` там, где сейчас
теряется stderr.
*Приёмка:* `6.34 on_empty` info = 0 (у всех явная политика); таблица
`handles_failure`/`streams` в `doc/state/06-plugin-catalog.md`.

### P5 — Документы, бенчмарк, приёмка

- Обновить `doc/state/05-plugin-engine.md`, `06-plugin-catalog.md`,
  `11-data-formats.md`, `README.md`, `CHANGELOG.md`.
- `verify_docs.py` — зелёный; `audit_plugins.py --strict` — зелёный.
- Повторить `scripts/bench_representative.py --runs 3`: отрицательное сжатие
  отсутствует, answer-переход не ухудшил экономию (дельта объяснена).
- Полный набор тестов, coverage 100%.

## 3. Задачи

| ID | Задача | Файлы | Зависит | Приёмка |
|---|---|---|---|---|
| P0.1 | Pass-through 4.20 | `exec.py`, `rowview.py`, `config.py`, docs | — | короткая одиночная команда → inline |
| P0.2 | `_meta.hint` условно | `hints.json`, `exec.py` | P0.1 | нет пути в `_meta` при самодостаточных строках |
| P0.3 | Убрать ссылки из hint | 12 `plugin.py`, golden | — | `6.37 hint-link` = 0 |
| P0.4 | Решение по inline-бюджету | `config.py`, docs | P0.1 | решение зафиксировано |
| P1.1 | `caption` всем | 50 `plugin.py` | — | аудит 6.35 = 0 |
| P1.2 | Удалить `git__parent.json` | golden | — | нет мёртвых golden |
| P1.3 | Согласовать 6.25 | `constitution.md`, `11-data-formats.md` | — | аудит 6.25 = 0 |
| P2.1 | Расширить 6.18 | `constitution.md`, docs | — | каждый плагин имеет slug |
| P2.2 | `doc.answer()` по доменам | 50 `plugin.py` | P2.1 | все отвечают |
| P2.3 | `expect_answer` в golden | golden, tests | P2.2 | 100% кейсов |
| P2.4 | `audit_plugins.py --strict` | `audit_plugins.py`, CI | P2.2 | 0 ошибок |
| P3.1 | Матрица golden | golden | P2.3 | ≥4 формы/плагин |
| P3.2 | Ratchet-сэмплы | `tests/samples`, `16-ratchet-inventory.md` | P3.1 | инвентарь обновлён |
| P4.1 | `on_empty` явно | 50 `plugin.py` | — | info = 0 |
| P4.2 | `handles_failure` | test/lint/build/pkg | — | таблица + тест |
| P4.3 | `streams` | build/pkg/lint | — | stderr не теряется |
| P5 | Документы и бенчмарк | docs, `benchmark/` | все | всё зелёное |

## 4. Риски

| Риск | Митигация |
|---|---|
| Answer-переход меняет привычный view и ломает агентов | поэтапно по доменам; golden + `expect_answer`; digest остаётся доступен через `--detail full`/`--expand` |
| `expect_answer` раздувает golden | хранить только ключи/значения, не полный текст; полный view — отдельный byte-for-byte кейс |
| Pass-through скрывает полезный digest очень короткого вывода | 4.20 ограничивает 1500 байтами и только одиночной командой; при `--filter`/`--detail` не применяется |
| Повышение `inline_max_bytes` увеличивает токены пачки | сначала замер; порог в конфиге, не в аргументах (4.6) |
| Правка 6.18 — ломающее изменение контракта | мажорная правка конституции + `11-data-formats.md` + тесты; старые slug сохраняются |

## 5. Definition of Done

- F1–F9 из аудита закрыты; `python3 scripts/audit_plugins.py --strict` — 0.
- Все 50 плагинов: `answers`, `caption`, явный `on_empty`, golden ≥4 форм,
  `expect_answer`.
- Ни один плагин не рекламирует `stdout.path`/`view.path` в успехе; 4.20
  реализован и протестирован.
- Полный набор тестов зелёный, coverage 100%, `verify_docs` и аудит strict —
  зелёные, бенчмарк без отрицательного сжатия.

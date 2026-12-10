# 22. Укрепление плагинов v2 (аудит плана + спецификация к реализации)

**Статус:** план доработан по результатам аудита v1 · **Дата:** 2026-12-10 ·
**Зависимости:** [аудит плагинов](../audit/2026-12-10-plugins.md),
[план 20](20-plugin-tools.md), [план 21](21-plugin-implementation.md),
конституция 4.20, 6.17–6.37.
**Граница:** 50 существующих плагинов и слой вывода. Новые плагины ассортимента
v0 (`test/vitest`, `test/npm-test`, `git/reflog` и др.) — отдельный план.
`children`, диспетчер и формат row не меняются.

## 0. Аудит плана v1: что было слабо

| Пробел v1 | Чем грозил | Решение в v2 |
|---|---|---|
| P0.1 описан одной строкой | реализация без конфиг-ключей, safe-list и guard'ов | task card P0.1: точный алгоритм, ключи `passthrough.*`, метрики, тесты |
| P0.3 меняет `hint`, но golden проверяет hint байт-в-байт | тихие расхождения, ручные правки 52 кейсов | P1.4: генератор golden с `--check`/`--update`, обзор diff |
| `answers` раздавался по доменам (`read/*` → `locations`) | потеря содержимого `cat/head`, ответ хуже digest | D4: `read/*` и `gh/api` — исключение `answers: none` с обоснованием |
| Нет состава ответа по каждому плагину | реализитель угадывает ключи | §4: матрица 50 строк — slug, counts/items, on_empty, handles_failure, streams, hint |
| Не учтено, что `answer()` заменяет digest | `cat` мог потерять текст окна | D4 + D5: для content-delivery digest остаётся, answer не объявляется |
| Нет раздела безопасности | риск утечки секретов, маркеров, binary, nondeterminism | §2.2: S1–S12 + тесты |
| Нет критериев эффективности | «работает» ≠ «полезно» | §2.3: E1–E8, замеры на benchmark/ratchet |
| Нет rollout/rollback | смена view ломает агентов | §6: per-domain rollout, `passthrough.enabled`, `--detail full`/`--expand` |
| Нет генератора golden | ручное обновление 52 кейсов | P1.4 |
| `tests`-атрибут и 6.25 устарели | аудит формально падает | P1.3: golden-файл — источник истины |
| Мёртвый `git__parent.json` | шум в golden | P1.2 |

## 0. Статус реализации

Реализовано (коммиты `f673de6e`, `a320f6ba`): P0.1–P0.3, P1.1–P1.4, P2.1–P2.3,
P3.1, P4.1–P4.3, документы/аудит (P5). `scripts/audit_plugins.py --strict` = 0;
golden — 202 кейса в 50 файлах; coverage 100%.

Отклонения от первоначальной матрицы (зафиксированы в коде и CHANGELOG):

- `search/*` не объявляет `answers` (расширение D4): их ценность — совпадения с
  группами (byte-range groups), answer-only обрезал бы содержимое.
- Ответ публикуется, только если он не проигрывает digest'у по содержанию
  (6.20/6.23): иначе digest компактнее и полнее (длинные пути/URL, группировка).
- Ratchet-бейзлайны обновлены под answer-view: для маленьких выводов, где ответ
  больше источника, `expect_view: false` (inline/raw самодостаточен).

Аудит достаточности (6.20) — `scripts/audit_sufficiency.py`: 50 плагинов,
4 адверсариальных случая, 0 пробелов; отчёт
[audit/2026-12-10-answer-sufficiency.md](../audit/2026-12-10-answer-sufficiency.md).

## 1. Решения

**D1. Pass-through только если digest не опубликован.** 4.20 применяется к
одиночной короткой команде **и** только когда плагин не создал `view`
(например, ratio-gate вернул `skipped_not_smaller`). Если плагин опубликовал
digest — digest важнее: он уже отвечает на вопрос команды. Это уточнение 4.20.2
(правка конституции — часть P0.1).

**D2. `_meta.hint` условен.** Подсказка про `stdout.path` добавляется только
если в пачке есть строка без inline-текста и без полного view (или с
усечением/ошибкой). При всех самодостаточных строках — только
`ok N/N. Do NOT read stdout/stderr/view unless a row hint asks for it.`

**D3. Новый состав `answers`.** Кроме существующих slug добавляются:
`ref_list` (`git/branch`, `git/remote`), `push_result` (`git/push`),
`commit_result` (`git/commit`), `http_result` (`build/curl`).
`pkg/npm-ls` переезжает в `inventory`. Правка 6.18 + `11-data-formats.md` +
тесты — P2.1.

Обязательные ключи новых slug:

| Slug | `counts` | `items` | `where` |
|---|---|---|---|
| `ref_list` | `refs` | `<name> <sha|url>` | full/view |
| `push_result` | `updated`, `rejected`, `new` | `<branch> -> <sha>` | full/errors |
| `commit_result` | `files`, `insertions`, `deletions` | `<path>` | full/view |
| `http_result` | `http_code`, `bytes` | `none` | full/view |

**D4. Исключение для content-delivery.** `read/*` и `gh/api` не объявляют
`answers`: их ценность — само содержимое/JSON, а не ответ на вопрос; answer-only
обрезал бы содержимое (6.19 ограничивает 40 строк). Для них digest остаётся
основной формой, `expect_answer` не требуется. Аудит принимает `answers: none`
только для белого списка `read/*`, `gh/api`; для остальных — ошибка.

**D5. `answer_only` и отказ.** Плагин, объявивший `answers`, обязан вызвать
`doc.answer(...)`; иначе движок отдаёт `skipped_no_answer` + hint (6.24).
Ответ не публикуется, если он больше источника (6.23).

**D6. Golden — источник истины.** `tests/golden/manifests/*.json` остаётся
byte-for-byte; атрибут `tests` в классах не возвращается. 6.25 переформулируется
как «golden-файл (или `tests`)». Генератор `scripts/gen_plugin_golden.py`
умеет `--check` (CI) и `--update` (после явного решения).

**D7. Подсказки.** Успех: без `stdout.path`/`view.path`; провал: путь допустим,
если он нужен для диагностики. У test/lint/build/pkg обязателен `hint_ok`.
`--read FILE +1 100` — команда CLI, а не spill-ссылка; допустим.

**D8. `on_empty` — явно для каждого плагина** (таблица §4). Default `warn`
остаётся только там, где пустой вывод действительно подозрителен.

**D9. `handles_failure`/`streams` — по фикстурам.** До реализации P4 снимаются
факты: какие инструменты пишут ошибки в stderr и дублирует ли recovery строки.
Решение фиксируется таблицей и тестом «failure retention».

**D10. Никаких новых сущностей.** `children` для git не вводится; новые плагины
не добавляются; формат row/`_meta` не расширяется без версии и docs (5.2).

## 2. Требования

### 2.1 Функциональные

Каждый плагин обязан:
1. объявить `caption` (ASCII, ≤80, English) и, кроме исключений D4, `answers`;
2. в `transform` построить ответ по §4: `verdict`, полные `counts`, `items`
   (только влияющие на решение), `where` (путь/ошибки);
3. сохранить digest-форму как источник содержимого там, где answer не объявлен;
4. обрабатывать пустой вывод по явной политике `on_empty`;
5. не терять stderr: `streams="both"` там, где инструмент пишет диагностику
   в stderr;
6. иметь golden ≥4 форм (§5) и `expect_answer` для каждого answer-кейса.

### 2.2 Безопасность (S1–S12)

| # | Требование | Проверка |
|---|---|---|
| S1 | Плагин не читает файлы, сеть, время, случайность (6.29) | аудит `6.29 io`; source-scan |
| S2 | Плагин не выдумывает факты и не редактирует секреты (6.29) | golden; ручная проверка |
| S3 | Маркеры агентов нейтрализуются в view и pass-through (6.14) | тест `<system-reminder>` в stdout |
| S4 | NUL/binary/invalid UTF-8/huge line не инлайнятся (4.6, 4.20.2) | тесты guard'ов |
| S5 | Одинаковый вход → одинаковый вывод (6.4) | двойной прогон golden |
| S6 | Ошибка плагина — fail-open, оригинал сохранён (`plugin_error`) | тест исключения в transform |
| S7 | Ответ/digest не больше источника; отрицательного сжатия нет (6.23, 6.32) | benchmark E4, answer gate |
| S8 | Усечение всегда с маркером (6.31) | golden на `…[cut]`, `omitted` |
| S9 | Никаких директив/обещаний безопасности в hint (4.10–4.18, 6.26) | аудит текста hint |
| S10 | Spill верифицируется по sha256; подмена не молчит (4.5) | integrity-тесты |
| S11 | Конфиг валидируется до запуска, rc 2 (4.6) | тесты `config.py` |
| S12 | Новые поля row/`_meta` — только с версией и docs (5.2) | `verify_docs`, обзор |

### 2.3 Эффективность (E1–E8)

| # | Требование | Метрика |
|---|---|---|
| E1 | Ответ достаточен без чтения `stdout.path` | тест «answer sufficiency» на каждый answer-плагин |
| E2 | Экономия токенов не хуже ratchet-базы | `benchmark/16-ratchet-inventory.md`, `--gain` |
| E3 | Нет лишних ссылок на вывод | `audit_plugins.py` → `6.37 hint-link` = 0; `_meta.hint` без пути |
| E4 | Нет отрицательного сжатия на ошибках | `bench_representative.py`: `error_cases ≥ 0` |
| E5 | Нагрузка плагина не заметна | transform ≤ 5 мс на 100 КБ (замер, не жёсткий гейт) |
| E6 | Формы вывода покрыты golden | ≥4 формы/плагин, `6.33` = 0 |
| E7 | Подсказка полезна и не ведёт к лишнему чтению | успех без пути; провал — с путём при необходимости |
| E8 | stderr не теряется | тесты `streams="both"` для cargo/npm/docker |

### 2.4 Совместимость (C1–C5)

- **C1.** Raw-каналы (`stdout`, `stderr`, `read`) и rc не меняются.
- **C2.** JSON Lines и схема row — без удаления/переименования полей.
- **C3.** `--detail full` и `--expand` продолжают доставать оригинал.
- **C4.** Новые ключи конфига (`passthrough.*`) документируются и валидируются.
- **C5.** Answer-переход — по доменам; до и после домена golden зелёный.

## 3. Фазы и task cards

### P0 — Ссылки на вывод (высший приоритет)

**P0.1. Pass-through 4.20 + уточнение «digest отсутствует».**

Алгоритм (после `results`, до проекции):
1. `passthrough.enabled` (default `true`), иначе выйти.
2. `len(results) == 1`, иначе выйти.
3. `stdout.bytes` в `(0, passthrough.max_bytes]` (default 1500), иначе выйти.
4. Нет `--filter`/`_filter`, `detail == "meta"`, нет `source_error`,
   `binary`, `dup_of`; иначе выйти.
5. **`row["view"] is None`** (плагин не опубликовал digest); иначе выйти —
   digest важнее.
6. Пометить `row["_passthrough"]=True`, `processing.state="passthrough_inline"`,
   `applied += ["passthrough_inline"]`, `view` не создавать, `hint=""` (4.20.4).
7. Spill сохраняется (`keep_spill=true`).

Проекция: в `rowview._shape_row` для `_passthrough` инлайнить stdout до
`passthrough.max_bytes` независимо от `inline_max_bytes`; текст проходит
`_inline_text` (NUL/UTF-8/secret guard), `ansi_strip` и safe-list (4.20.3).
`tokens_emitted` считается по факту; `net_saved` не накручивается (4.20.6).

*Файлы:* `multi_cli/exec.py`, `multi_cli/rowview.py`, `multi_cli/config.py`,
`multi_cli/plugins/_engine.py` (safe-list helper), `doc/state/02-cli-config.md`,
`doc/state/03-exec.md`, `doc/constitution.md` (4.20.2).
*Тесты:* `tests/test_passthrough.py` — 294 байта → `stdout.text`, нет `view`;
1500/1501 граница; `--filter`/`--detail full`/`source_error`/`view` отключают;
секрет/NUL/UTF-8 не инлайнятся; `<system-reminder>` нейтрализован; metrics.
*Приёмка:* `multi-exec --cmd 'id=ls :: ls doc/state'` → текст, не путь.

**P0.2. Условный `_meta.hint`.** Убрать путь из `exec.hint_success`; после
проекции вычислить `need_path`: есть строка с `stdout.path` без `text` или
`view.path` без inline; только тогда добавлять `view_file`-подсказку.
`hint_partial`/`hint_all_failed` не трогать.
*Тесты:* все строки self-sufficient → нет `stdout.path`; есть path-only строка →
подсказка есть; падение → `view_file` остаётся.

**P0.3. Очистка hint 6 плагинов** (`build/curl`, `build/docker-build`,
`build/npm-i`, `build/npm-install`, `gh/run-view`, `git/diff`): успех без пути
(`hint_ok`), провал — с путём при необходимости. `test/pytest`,
`test/pytest-module` уже соответствуют (hint провала + `hint_ok` без пути).
*Тесты:* `audit 6.37 = 0`; golden hint обновлён генератором.

**P0.4. Inline-бюджет пачки.** Замерить распределение stdout в benchmark; решение
по `row.inline_max_bytes` (оставить 200 или поднять до 600–800) зафиксировать в
`02-cli-config.md` и CHANGELOG. Если поднимать — тесты порогов и token-бенч.

### P1 — Метаданные и гигиена

**P1.1. `caption` для 50** — ASCII English, ≤80, без директив; аудит 6.35 = 0.
**P1.2. Удалить `tests/golden/manifests/git__parent.json`.**
**P1.3. Согласовать 6.25:** golden-файл — источник истины; `tests` необязателен.
Правка конституции + `11-data-formats.md` + аудит.
**P1.4. `scripts/gen_plugin_golden.py`:** `--check` (сравнивает текущий вывод с
golden, rc 1 при расхождении) и `--update` (перезаписывает после явного
решения). Тест на идемпотентность. Это снимает ручное обновление 52 кейсов.

### P2 — Контракт ответа (ядро)

**P2.1. Правка 6.18** (D3): новые slug, `pkg/npm-ls` → inventory, исключения D4.
**P2.2. Реализация `doc.answer()` по волнам:**

| Волна | Плагины | Что должно быть в ответе |
|---|---|---|
| W1 | `test/*`, `lint/*` | `verdict` (ok/failed), counts passed/failed/skipped/errors или errors/warnings, items — падения/файл:строка:правило, where |
| W2 | `build/*`, `pkg/*` | verdict, counts (errors/warnings/added/removed), items — ошибки, where |
| W3 | `git/status,diff,add,stash` | change_set: counts added/modified/deleted/untracked, items `<kind> <path>` |
| W4 | `git/log,show,blame`; `git/branch,remote`; `git/push`; `git/commit` | history/ref_list/push_result/commit_result по §4 |
| W5 | `search/*`; `docker/*`, `gh/*` (кроме `gh/api`), `pkg/npm-ls`, `build/curl` | locations/inventory/http_result |

Каждая волна: golden `expect_answer`, тест достаточности (без stdout), аудит
`6.17`/`6.19`/`6.25` = 0 для волны. Следующая волна — только после зелёной
предыдущей.
**P2.3. `audit_plugins.py --strict`** в приёмку (§7 конституции).
**P2.4. Совместимость:** до перехода домена ответ не включается; после —
`--detail full`/`--expand` остаются способами получить оригинал.

### P3 — Матрица golden

**P3.1. ≥4 формы на плагин** по §4: успех; провал; пусто; большой/усечённый;
вариант формата. **P3.2.** Ratchet-сэмплы для новых кейсов; обновить
`benchmark/16-ratchet-inventory.md`.

### P4 — Политики

**P4.1. `on_empty`** по таблице §4. **P4.2. `handles_failure`** по фикстурам
(тест failure retention). **P4.3. `streams`** по фактическому stderr
(cargo/npm/docker/kubectl/grep). Решения — в `doc/state/06-plugin-catalog.md`.

### P5 — Документы, бенчмарк, CI

`05-plugin-engine.md`, `06-plugin-catalog.md`, `11-data-formats.md`, `README.md`,
`CHANGELOG.md`; `verify_docs` и `audit --strict` в CI; повторный
`bench_representative.py --runs 3`; полная suite, coverage 100%.

## 4. Спецификация по каждому плагину

Обозначения: `answers` — slug или `none` (исключение D4); `on_empty` — политика;
`HF` — `handles_failure`; `streams` — какой поток анализирует плагин;
`hint` — политика подсказки; `golden` — минимальные формы.

| Плагин | answers | on_empty | HF | streams | hint | golden |
|---|---|---|---|---|---|---|
| `build/cargo` | verdict_failures | warn | нет | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/cargo-build` | verdict_failures | warn | да | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/curl` | http_result | warn | нет | stdout | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/docker-build` | verdict_failures | warn | да | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/npm-i` | verdict_failures | ok | нет | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/npm-install` | verdict_failures | ok | нет | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `build/npm-run` | verdict_failures | warn | нет | both | hint_ok обязателен; успех без пути | success; error; empty; large progress |
| `docker/kubectl` | inventory | warn | нет | both | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `docker/logs` | inventory | ok | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `docker/ps` | inventory | ok | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `gh/api` | none (generic JSON) | warn | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `gh/pr` | inventory | ok | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `gh/run` | inventory | ok | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `gh/run-view` | inventory | warn | нет | stdout | успех без пути; провал — с путём при необходимости | list; empty; error; large |
| `git/add` | change_set | message: git add completed (no stdout) | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/blame` | history | warn | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/branch` | ref_list | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/commit` | commit_result | message: commit created (no stdout) | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/diff` | change_set | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/log` | history | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/push` | push_result | message: push completed (no stdout) | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/remote` | ref_list | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/show` | history | warn | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/stash` | change_set | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `git/status` | change_set | ok | нет | stdout | успех без пути; провал — с путём при необходимости | non-empty; empty; large; format variant; failure |
| `lint/clippy` | verdict_failures | warn | да | both | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `lint/eslint` | verdict_failures | ok | да | stdout | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `lint/mypy` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `lint/prettier` | verdict_failures | ok | да | stdout | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `lint/ruff` | verdict_failures | ok | да | stdout | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `lint/tsc` | verdict_failures | ok | да | stdout | hint_ok обязателен; успех без пути | clean; errors; empty; config error |
| `pkg/npm-ls` | inventory | warn | нет | stdout | hint_ok обязателен; успех без пути | installed; already; empty; error |
| `pkg/pip-install` | verdict_failures | ok | нет | stdout | hint_ok обязателен; успех без пути | installed; already; empty; error |
| `pkg/pip3-install` | verdict_failures | ok | нет | stdout | hint_ok обязателен; успех без пути | installed; already; empty; error |
| `read/cat` | none (content delivery) | ok | нет | stdout | `--read` — команда CLI, не spill-ссылка | short; long/truncated; empty |
| `read/head` | none (content delivery) | ok | нет | stdout | `--read` — команда CLI, не spill-ссылка | short; long/truncated; empty |
| `read/nl` | none (content delivery) | ok | нет | stdout | `--read` — команда CLI, не spill-ссылка | short; long/truncated; empty |
| `read/sed` | none (content delivery) | ok | нет | stdout | `--read` — команда CLI, не spill-ссылка | short; long/truncated; empty |
| `read/tail` | none (content delivery) | ok | нет | stdout | `--read` — команда CLI, не spill-ссылка | short; long/truncated; empty |
| `search/find` | locations | ok | нет | both | успех без пути; провал — с путём при необходимости | matches; no matches; ambiguous; large |
| `search/grep` | locations | ok | нет | both | успех без пути; провал — с путём при необходимости | matches; no matches; ambiguous; large |
| `search/ls` | locations | ok | нет | both | успех без пути; провал — с путём при необходимости | matches; no matches; ambiguous; large |
| `search/rg` | locations | ok | нет | both | успех без пути; провал — с путём при необходимости | matches; no matches; ambiguous; large |
| `search/tree` | locations | ok | нет | both | успех без пути; провал — с путём при необходимости | matches; no matches; ambiguous; large |
| `test/cargo-test` | verdict_failures | warn | да | both | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |
| `test/go-test` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |
| `test/jest` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |
| `test/jest-npx` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |
| `test/pytest` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |
| `test/pytest-module` | verdict_failures | warn | да | stdout | hint_ok обязателен; успех без пути | pass; fail; empty; large traceback; collection error |

Уточнения по содержанию ответа:

- **`verdict_failures`**: `counts` обязан содержать `passed`, `failed`,
  `skipped`, `errors`; если инструмент не сообщают часть — `0`, а не пропуск
  (6.21). `items` — только падения и ошибки, не все строки.
- **`change_set`**: counts по видам изменений; `items` — `<kind> <path>`;
  lockfile-блоки — сводкой, полные пути — в `where`.
- **`history`**: counts `commits`; items `<sha> <subject>`; при `--stat` —
  counts файлов/строк, а не полный diff.
- **`ref_list`**: counts веток/ремоутов; items `<name> <sha|url>`.
- **`push_result`**: counts `updated/rejected/new`; items `<branch> -> <sha>`.
- **`commit_result`**: counts `files/insertions/deletions`; items путей.
- **`locations`**: counts `files/hits`; items `<path>:<line> <detail>`;
  при неоднозначном формате — `items: none` + hint (6.24).
- **`inventory`**: counts объектов; items `<name>=<value>`; JSON — компактно.
- **`http_result`**: counts `http_code/bytes`; без времени (недетерминизм, 6.29).
- **`script_result`** (generic): counts `lines`; items — только ошибки.

## 5. План тестов

| Уровень | Что проверяем | Где |
|---|---|---|
| Unit | парсеры counts/items на синтетике | `tests/test_plugin_answers.py` |
| Golden | byte-for-byte view/hint/state, `expect_answer` | `tests/test_manifest_golden.py`, golden |
| Свойства | одинаковый вход → одинаковый view; answer ≤ source | `tests/test_plugin_properties.py` |
| Безопасность | секреты, маркеры, NUL/UTF-8, huge line, fail-open | `tests/test_plugin_safety.py` |
| E2E | pass-through, `_meta.hint`, `--expand`/`--detail full` | `tests/test_passthrough.py`, `tests/test_exec.py` |
| Audit | `scripts/audit_plugins.py --strict` = 0 | CI |
| Достаточность | репрезентативные и адверсариальные выводы: факты в row+view | `tests/test_answer_sufficiency.py`, `scripts/audit_sufficiency.py --strict` |
| Bench | `error_cases ≥ 0`, экономия по семьям | `scripts/bench_representative.py` |

## 6. Rollout и rollback

1. **P0** включается сразу: он не меняет digest, только убирает лишние ссылки.
   Rollback — `passthrough.enabled=false` (конфиг).
2. **P2** — по волнам W1→W5. До волны домен работает как раньше; после волны
   ответ заменяет digest для этого домена. Откат — revert коммита волны
   (golden фиксирует границу).
3. **P3/P4** — только после зелёного P2 соответствующей волны.
4. Совместимость: `--detail full`/`--expand` дают оригинал; raw-каналы и rc не
   меняются; новые ключи конфига документируются.

## 7. Definition of Done

- F1–F9 аудита закрыты; `python3 scripts/audit_plugins.py --strict` — 0;
  `python3 scripts/audit_sufficiency.py --strict` — 0 (6.20).
- Все 50 плагинов: `caption`, `answers` (или законное `none` из D4),
  явный `on_empty`, golden ≥4 форм, `expect_answer` для answer-кейсов.
- 4.20 реализован; `_meta.hint` и hint'ы не рекламируют пути без необходимости
  (6.37); audit `hint-link` = 0.
- S1–S12 и E1–E8 подтверждены тестами/бенчмарком.
- Полная suite зелёная, coverage 100%, `verify_docs` и audit strict зелёные,
  бенчмарк без отрицательного сжатия.

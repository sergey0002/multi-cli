# 20-A. Аудит плана 20: сверка механики с кодом и лучшими решениями

**Дата:** 2026-12-09 · **Объект:** `doc/plan/20-plugin-tools.md` (v3 + §2.12/§2.13)
**Метод:** чтение движка (`multi_cli/plugins/_engine.py`, `_dispatch.py`,
`_lineops.py`, `_manifest.py`, `_metrics.py`, `rowview.py`, `exec.py`), тестов и
`doc/state/`; сравнение с rtk, Snip, token-saver, agentgrep, lean-ctx
(`references/rivals/`) и `research/02-competitors/`. Каждое утверждение ниже
подтверждено файлом и строкой либо явным отсутствием в коде.

## 1. Итог

| Класс | Кол-во | Что сделано |
|---|---:|---|
| Критические несоответствия коду | 5 | исправлены в плане (§2.2, §2.6, §2.10, §2.13, §5) |
| Высокие риски | 7 | исправлены либо добавлены в план как обязательные пункты |
| Средние | 14 | часть исправлена, часть вынесена в открытые вопросы |
| Низкие | 8 | зафиксированы, правка по мере реализации |

Главная находка: план описывал **желаемое**, но три его ключевые механики не
соответствовали текущему коду: `on_empty` (в коде — строка-сообщение, в плане —
политика), `status` (в коде — `ok|error|timeout|skipped`, в плане — `empty|fail_open`),
`answers` (в конституции 6.17–6.26 объявлен, в коде не реализован). Без правок
P1–P4 не могли бы быть приняты: golden-тесты и миграция 51 манифестов сломались бы.

## 2. Сверка с кодом

| # | Утверждение плана | Факт в коде | Вывод | Статус |
|---|---|---|---|---|
| A1 | `on_empty` — политика `ok/warn/error/original` | `_engine.py:644-653`: `on_empty` — **строка**; применяется только при пустом `text`, `status=ok`, `exit=0`; заменяет текст и ставит `_explicit_view` | План меняет семантику существующего ключа; миграция `git/add` не описана | **Исправлено:** §2.6 — строка = shorthand `message`, объект = политика; §5 — миграция |
| A2 | `status` ∈ `ok/empty/error/timeout/fail_open` | `row.status` ∈ `ok/error/timeout/skipped` (`doc/state/11-data-formats.md`); `processing.state` содержит `failed_fail_open`, `skipped_*` | Новый `status` нельзя писать в row, не сломав контракт; нужен производный статус документа | **Исправлено:** §2.2 — `OutputDoc.status` производный, `row.status` не меняется; добавлена таблица соответствия |
| A3 | Digest/`verdict`/`answers` — контракт ответа | В коде **нет** `answers`, `expect_answer`, `view.format=answer`, `skipped_no_answer` (grep по `multi_cli`, `tests` — пусто); конституция 6.17–6.26 — редакция 2 с follow-up | P1–P4 не могут опираться на нереализованный контракт; нужен отдельный пункт реализации | **Исправлено:** §5 — P3 включает реализацию 6.17–6.26; §2.13 — `answers` обязателен для отвечающих плагинов |
| A4 | Форма плагина — папка `manifest.yml` + `plugin.py` | `_manifest._candidate_dirs` (`_manifest.py:33-45`) сканирует только `sub/manifests/*.yml`; `generate_builtin_snapshot.py:8` — тот же glob; `test_builtin_snapshot_in_sync_and_no_yaml` уже падает | Папочная форма не загрузится и не попадёт в snapshot; миграция P4 сломает fallback без pyyaml | **Исправлено:** §5 — P3 loader + snapshot generator + тесты; P4 включает регенерацию |
| A5 | `Table`/`table.*` — новый вид вывода | `view.format` ∈ `lines|json|tree` (`_engine.py:~800`); `answer` не реализован; `table` отсутствует | Либо новый формат (правка конституции 6.11), либо таблица рендерится в `lines` | **Исправлено:** §2.13 — таблица = `digest`, сериализация в ASCII `lines`, `format` не расширяется |
| A6 | `original` публикуется вместе с digest | `_engine.py:~700`: `ratio_gate` и `_explicit_view`; `_write_view` пишет один текст; конституция 6.23 — `view.bytes <= source.bytes` | `digest + original` в одном view всегда больше источника → `skipped_not_smaller`; `original`-only не проходит ratio_gate | **Исправлено:** §2.2.1/§2.13 — `original` вне `view`, отдельное поле/канал; digest-гейт применяется к digest; original-only = `state=original_only`, gate bypass |
| A7 | `original` — «всегда полный оригинал» | Pass-through 4.20 уже инлайнит короткий вывод; дубли (`dup_of`) не имеют своего stdout; `rowview` режет каналы по `inline_max_bytes` | Нужны правила precedence, иначе двойная публикация и потеря предсказуемости | **Исправлено:** §2.2.1 — pass-through и дедуп приоритетнее; `original` только при наличии своего stdout |
| A8 | `original: str` — полный текст | Крупные выводы (до 500 КБ и больше) нельзя инлайнить; `rowview` публикует `{path,bytes,lines,sha256}` | Нужен ref-режим, иначе рост row и памяти | **Исправлено:** §2.13 — `original` = `{text}` при ≤ `original.max_inline_bytes`, иначе `{path,bytes,sha256}` + маркер; полный текст в spill |
| A9 | `min_input_tokens` | `_engine.py:~560`: `min_input_length` сравнивает `len(text)` — **символы**; `config` — байты (doc/state/02 §) | План 19 переименовывает; план 20 не должен вводить второй ключ | **Исправлено:** §2.6 — ссылка на план 19, один ключ `min_input_tokens` |
| A10 | Плагин получает весь `raw_text` | Движок уже читает spill целиком (`_read`), но для больших выводов это дорого; agentgrep ограничивает optimized capture и disclosing cap | Нужен guard на вход плагина, иначе OOM/лаги на больших логах | **Исправлено:** §2.2 — `plugin.max_input_bytes` (default 1 МБ), сверх — `skipped_plugin_input`, raw остаётся |
| A11 | Дети по `status: error` — digest ошибок | `handles_failure` в коде лишь освобождает от critical recovery (`_engine.py:~760`); не требуется для error-digest | Плагин, который не умеет в ошибки, может потерять причину сбоя | **Исправлено:** §2.10/§4 — error-digest обязан объявлять `handles_failure: true`, тест «failure retention» |
| A12 | Плагины для `read/*` | `_process_read` (`_engine.py:219-300`) не вызывает манифесты вообще; `--read` — отдельный путь | План не должен обещать Python-обработку `--read`-строк | **Исправлено:** §2.1 — область действия: exec-строки (stdout); `--read` остаётся отдельным контуром |
| A13 | `children` заменяет/дополняет `chain` | `chain` существует, глубина 2, visited-set (`_engine.py:~660`); `children` не реализованы | Нужны правила сосуществования, иначе двойная обработка | **Исправлено:** §2.10 — `children` приоритетнее; `chain` сохранён для YAML-only; одновременно — ошибка загрузки |
| A14 | Миграция 51 манифестов «байт-в-байт» | `builtin_snapshot` уже не в sync (тест падает); `ratchet_known_plugins.json` — плоский список имён; `verify_docs` считает ключи | Миграция должна обновить snapshot, ratchet, verify_docs, иначе приёмка не пройдёт | **Исправлено:** §5 — чек-лист P4 (snapshot, ratchet, verify_docs, golden) |
| A15 | `processing.applied[]` — путь цепочки | `proc.plugin` сегодня `a->b` для chain; `applied` — плоские стадии | Нужен один формат пути и обратная совместимость | **Исправлено:** §2.10 — `processing.chain[]` + `plugin` = `a->b`; `applied` остаётся стадиями |

## 3. Сверка с лучшими решениями

| Механика | Источник | В плане 20 | Действие |
|---|---|---|---|
| `exclude_flags`: явный `--porcelain`/`--json` = «пользователь хочет машинный формат, не трогать» | Snip README:392, 683 | нет | **Добавлено:** `match.exclude_argv` + `when.attrs_not` (§2.6, §2.10) |
| `filter_stderr`/выбор потока | rtk `src/filters/README.md` | `streams` в `OutputDoc`, но нет политики | **Добавлено:** `streams: stdout|stderr|both` на уровне плагина/ребёнка |
| `match_output` — short-circuit по содержимому | rtk | `when.match` у детей | Достаточно; пример добавлен |
| `handles_failure` + тест «failure retention» | token-saver `processors/base.py` | только упоминается | **Добавлено:** обязательный флаг и тест для error-digest |
| Drain-then-decide, tee recovery, parity gates | agentgrep README:179-198 | spill-then-process есть; parity-гейты неявные | **Добавлено:** в приёмку P4 — exit-code parity, stderr parity, raw exactness |
| Repeat cache по command+hash | lean-ctx | нет (есть dedup) | Out of scope; зафиксировано как future |
| Inline-тесты на каждый фильтр | rtk `[[tests]]` | `tests:` golden | Достаточно; усилено требованием 100% покрытия новых модулей |
| Приоритет project > global > builtin | rtk/Snip | env + builtin | Открытый вопрос: user-level каталог (`~/.config/multi-cli/plugins`), без trust-реестра |
| Парсер pytest: totals/progress/sections/summary | token-saver `test_output.py` | контракт `total/passed/failed/skipped` | **Добавлено:** golden-кейсы (progress, sections, parametrized IDs, summary) |
| Token budget на вывод | token-saver | план 19 | Ссылка добавлена |
| Warning collapse по типам | token-saver | `group_by`/`table` | Пример добавлен |
| `on_empty` — сообщение | rtk/Snip | политика | **Согласовано:** строка = shorthand `message` |

## 4. Дефекты плана и правки

### 4.1. Критические (исправлены)

1. **`on_empty`: строка vs политика.** Введена двойная форма:
   `on_empty: "message"` (легаси, = `message`) и
   `on_empty: {policy: ok|warn|error|original|message, message: "..."}`.
   Политики: `ok` — пусто ожидаемо, без синтетического текста; `warn` — default,
   пустой view + hint; `error` — `verdict: failed` + `state=empty_error`, **exit не
   меняется** (конституция 6.2); `original` — показать пустой оригинал как есть;
   `message` — синтетическая строка (текущее поведение).
2. **`status`: производный, не row.** `OutputDoc.status` вычисляется движком;
   `row.status` остаётся `ok|error|timeout|skipped`. Таблица соответствия — §2.2.
   Добавлен `skipped` (плагин не вызывается).
3. **`answers` не реализован.** P3 теперь включает реализацию 6.17–6.26:
   `answers`, `expect_answer`, `view.format=answer`, `skipped_no_answer`,
   byte-gate. Без этого Python-плагины не смогут отвечать по контракту.
4. **Папочная форма не загружается.** P3: `_candidate_dirs` сканирует
   `sub/manifests/*.yml` **и** `sub/*/manifest.yml`; `generate_builtin_snapshot.py`
   включает папочные манифесты; тест snapshot обновляется. P4: регенерация.
5. **`original` vs `view`/ratio/pass-through/dedup.** `original` — отдельное поле,
   не часть `view`; digest-гейт применяется к digest; `original`-only обходит
   ratio_gate (`state=original_only`); pass-through и дубли приоритетнее;
   крупный `original` публикуется как ref (`path/bytes/sha256`), полный текст — в spill.

### 4.2. Высокие (исправлены/добавлены)

6. **`caption`: язык и публикация.** Конституция 6.16 и 4.10–4.18 требуют ASCII
   English для hint; примеры плана были на русском. Решено: `caption` — ASCII
   English, ≤ 80 символов, без директив; по умолчанию **не публикуется** в compact
   (4.19), доступен в полном row и документации. Это metadata для выбора плагина,
   а не ежестрочная строка.
7. **`Table` и формат.** Таблица — `digest`, рендерится в ASCII `lines`;
   `view.format` не расширяется (конституция 6.11 без изменений). Добавлены правила
   детерминизма: порядок колонок, сортировка с tie-break по всем колонкам,
   числа в ASCII, `to_text` — фиксированная сетка.
8. **`when` неполон.** Добавлены `attrs_not` (отрицание по атрибутам), `streams`,
   `raw_match` (по `raw_text`), синтаксис `exit` (`0`, `!=0`, список), `attrs` —
   subset (все перечисленные должны совпасть), `default`-ребёнок.
9. **`capabilities` — закрытый список.** `lines`, `group`, `tree`, `table`,
   `sort`, `stats`, `critical`, `json`, `rank`. Нет инструмента → плагин не
   загружается, причина в отчёте (§2.7).
10. **`handles_failure` обязателен для error-digest.** Плагин, который строит
    digest по `status: error`, обязан объявить `handles_failure: true` и пройти
    тест «failure retention» (все строки, меняющие решение, сохранены).
11. **Guard входа плагина.** `plugin.max_input_bytes` (default 1 МБ): превышение —
    `state=skipped_plugin_input`, raw сохраняется; plugin не вызывается.
12. **`metrics`/`caption` vs 4.19.** В §2.13 оба поля помечены как «полный row/
    отладка», в compact не публикуются; `caption` — metadata.

### 4.3. Средние (частично исправлены, частично — открытые вопросы)

13. `Plugin.lines(doc)` дублирует `doc.lines` — оставлен как sugar для YAML,
    рекомендован `doc.lines`; в §2.3 добавлена пометка.
14. `keep_raw(doc)` = `doc.with_original()` — зафиксировано.
15. `replace(text)` сохраняет `original`; `with_original()` устанавливает;
    `clear_original()` снимает — добавлено в §2.2.1.
16. Ребёнок не видит `original` родителя как вход: его `text` — результат
    родителя, `raw_text` — исходный вывод; `original` — только выход — §2.10.
17. `when.match` — по текущему `text`; `raw_match` — по `raw_text` — §2.10.
18. `when.attrs` — subset; значения — точные строки — §2.10.
19. `when.exit` — `0`, `!=0`, список — §2.10.
20. `children.default` — имя ребёнка, если никто не подошёл — §2.10.
21. `chain` и `children` одновременно — ошибка загрузки — §2.10.
22. `--read`-строки вне области Python-плагинов — §2.1.
23. `on_empty` применяется до `original`; `on_empty: original` не подавляется
    `original: never` — таблица precedence — §2.2.1.
24. `fail_open` → `processing.state=failed_fail_open`; `OutputDoc.status=fail_open` —
    соответствие — §2.2.
25. `processing.chain[]` — путь; `proc.plugin` — `a->b` — §2.10.
26. Миграция P4: snapshot, ratchet, verify_docs, golden — чек-лист — §5.

### 4.4. Низкие (зафиксированы)

27. `budget` — токены, default из конфига `plugin.budget_tokens` (0 = без лимита).
28. `stats` — nearest-rank перцентили, ключи `count/min/max/avg/p50/p95`.
29. `group_by` — порядок первого вхождения, затем ключ.
30. `treegroup` — API узла из плана 18, в плане 20 не дублируется.
31. `caption` vs `hint`: caption — что делает плагин, hint — что делать агенту;
    не дублируют друг друга.
32. Числа §2.12 — оценки до прогона `kilo_history_stats.py`; помечены.
33. Master не содержал P0-код (только docs) — исправлено зеркалом файлов P0.
34. `min_input_tokens` — один ключ (план 19), без дублирования.
35. `on_empty` у `git/add` мигрирует в `{policy: message, message: ...}`.

## 5. Что изменено в этом коммите

- `doc/plan/20-plugin-tools.md`: §2.1 (область), §2.2 (status-таблица, guard,
  `original`), §2.2.1 (precedence/ref), §2.3 (замечание о `lines`), §2.6
  (`on_empty`-схема, `original`, `caption`, `streams`, `exclude_argv`,
  `min_input_tokens`), §2.10 (`when` расширен, `default`, `chain`), §2.11 (L2),
  §2.12 (замечание об оценках), §2.13 (ref, `metrics`/`caption`, `answers`),
  §4 (`handles_failure`), §5 (P3/P4 задачи, чек-лист, журнал), §6 (тесты), §9.
- `doc/constitution.md`: 6.1 (ссылка), 6.28 (`original` вне view, ref),
  6.32 (gate/bypass), добавлены 6.34 (пустой вывод), 6.35 (`caption`), редакция 2.3.
- `doc/plan/20-audit.md` — этот документ.

## 6. Открытые вопросы — решения (2026-12-09)

1. **Каталоги плагинов — drop-in.** Решено: «закинул в папку — работает».
   Автозагрузка из `<cwd>/.multi-cli/plugins/` и
   `~/.config/multi-cli/plugins/`; приоритет env > проект > пользователь >
   встроенные; shadowing с записью в отчёт; без реестров и trust-промптов.
   Закреплено в плане §2.1/§2.7 и конституции 6.36.
2. **Язык `caption` — ASCII English.** Решено для единообразия с hint (6.16).
3. **`on_empty: error`** — решено: `verdict: failed`, `state=empty_error`,
   **exit не меняется** (6.2); row.status остаётся `ok`.
4. **Repeat cache** — вне плана 20: текущего dedup (`dup_of`) достаточно;
   кэш повторных команд — отдельная задача, если статистика покажет пользу.
5. **Table format** — решено: таблица рендерится в ASCII `lines`, новый
   `view.format` не вводится (конституция 6.11 без изменений).

## 7. Чек-лист приёмки P1–P5 (после аудита)

- [ ] P1: `OutputDoc` + `tools/`; golden без изменений; `plugin.max_input_bytes`.
- [ ] P2: `Table` детерминирован; `stats` в токенах; YAML-форма `table.*`.
- [ ] P3: loader видит папки; snapshot включает `manifest.yml`; реализованы
      6.17–6.26 (`answers`, `answer`, `skipped_no_answer`); `capabilities`; дети.
- [ ] P4: 51 манифест мигрирован; snapshot/ratchet/verify_docs обновлены;
      parity-гейты (exit, stderr, raw); `handles_failure`-тесты; byte-for-byte golden.
- [ ] P5: `doc/state/05`, `06`, `11`, README, CHANGELOG; покрытие 100%.

# 17. Экономия и компактность вывода: план доработок

**Дата:** 2026-12-09 · **Основа:** [doc/constitution.md](../constitution.md),
[research/03](../../research/03-gaps-and-recommendations.md),
[research/05](../../research/05-rivals-code-study.md),
[benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md),
[benchmark/15-benchmark-report.md](../../benchmark/15-benchmark-report.md) · **Граница:** без моделей,
эмбеддингов, tree-sitter, прокси-режимов и сетевых зависимостей (конституция 2.1/2.8).

План составлен по результатам локальных замеров в этом репозитории и сверки с
текущей документацией `doc/state/*`. Каждая задача указывает, какие документы и
тесты обязаны быть обновлены, чтобы `doc/state/verify_docs.py` и
`python3 -m pytest` оставались зелёными.

## 0. Факты, на которых строится план

### 0.1. Замеры (этот репозиторий, `--detail meta`, токены = bytes/4)

| Сценарий | Сырой вывод | Inline | Итог |
|---|---:|---:|---|
| Батч 5 позиций (`git status`, `git log`, `ls -la`, `rg --stats`, `--read 200`) | 54 884 B (13 721 ток.) | 5 418 B (1 354 ток.) | **−90,1%** |
| `multi-search`, 2 паттерна по `multi_cli` | 17 324 B (сырой `rg`) | 2 415 B | **−86%** |
| Одиночная команда `echo hi` | 3 B | 1 041 B (row 625 + `_meta` 414) | отрицательно |
| `pytest` с 2 падениями (785 B raw) | 785 B | view 1 051 B, `ratio 1.339`, `state=applied` | **view дороже оригинала** |

Разбор одной строки `echo hi` (625 B): `stdout` 178 B, `stderr` 178 B (пустой
канал!), `processing` 118 B, остальное — мелочь; `_meta.hint` — 250 B
статической справки `info.view_file` на любой успешный прогон.

### 0.2. Подтверждение в ratchet-инвентаре (`benchmark/16`)

Гейт `scripts/audit_ratchet.py` (`shown_bytes*5 <= raw_bytes*4`, т.е. экономия
≥20%) уже фиксирует проблему «view дороже raw»: `lint/tsc` −355,4%,
`lint/eslint` −304,9%, `lint/mypy` −282,1%, `lint/clippy` −195,5%,
`build/cargo-build-error` −133,5%, `git/status` −0,8% — gate=FAIL.

### 0.3. Причина в коде

- `always_view: true` (23 манифеста) ставит `row["_explicit_view"]`
  (`multi_cli/plugins/_engine.py:574-575`; явный запрос view — `_engine.py:537`),
  что отключает ratio-gate (`_engine.py:673-674`) — view публикуется даже при
  `ratio > 1`.
- В тело view дописываются аддитивные блоки: `errors_section`
  (`SUMMARY: N error line(s)`, `_engine.py:191-199` и `_engine.py:641-647`),
  `stderr_diagnostics` (`_engine.py:604-615`), хвост `critical_recovery`
  (`_engine.py:630-637`) — они раздувают view относительно источника.
- `min_input_length` глобально выключен (`config.py:29`), в манифестах не
  используется, хотя движок его поддерживает (`_engine.py:417`,
  `_engine.py:492-502`).
- Пустой канал публикуется полным кортежем `{path, bytes, lines, sha256}`
  (`exec.py:308-330`; row дубля — `exec.py:277-303`), `cmd_executed` дублирует
  `cmd` при отсутствии rewrite.
- `_meta.hint` на успехе всегда дополняется справкой `info.view_file`
  (`exec.py:1109-1113`).

### 0.4. Расхождения с конституцией (найдены при сверке)

1. `hint` отсутствует в row успешной позиции без подсказок плагина/диагностики —
   конституция 4.11 требует присутствия в каждой строке.
2. Конституция 5.2 и `doc/state/*` ссылаются на `batch-calls.mdc`, файл удалён и
   заменён на `start.mdc` — ссылки нужно перевести.
3. Конституция 4.2/4.5 объявляют `cmd_executed` и полный кортеж канала
   обязательными — задача T3 требует явной поправки (см. T3.3).

## 1. Жёсткие границы плана

- Ничего из: LLM/ML-сжатие, эмбеддинги, tree-sitter/AST, прокси-режимы,
  redaction секретов, авто-перезапись команд в PreToolUse (конституция 2.1,
  2.2, 2.6, 2.8).
- Оригинал вывода всегда достижим: `stdout/stderr/read.path`, `--expand`,
  `--raw`, `--detail full` (2.4).
- Критические строки не теряются: view **или** `<id>.errors` (2.5, 6.3).
- `status`/`exit`/коды возврата не редактируются (3.2, 6.2).
- Любое изменение полей row/`_meta`, схемы манифеста и ключей конфига —
  синхронно с `README.md`, `start.mdc`, `doc/state/*`, `CHANGELOG.md` и версией
  (конституция 5.2).
- 100% покрытие statements+branches сохраняется (`pyproject.toml`
  `--cov-fail-under=100`).

## 2. Задачи

### T1 (P0). Потолок «view никогда не дороже оригинала» + разделение тела и адденд

**Цель.** Устранить публикацию view, который больше источника (замер: 785 B →
1 051 B; `benchmark/16`: до −355%).

**Изменения.**
1. `multi_cli/plugins/_engine.py`: разделить кандидата на `body` (результат
   state_machine/line_ops/preview/safe-list) и `addenda`
   (`stderr_diagnostics`, `critical_recovery`, `errors_section`).
2. Правило публикации: `len((body+addenda).encode()) > orig_bytes` →
   сначала отбросить адденды (`applied.append("addenda_dropped")`, факты остаются
   в `<id>.errors` и stderr-spill), затем, если `body` всё ещё больше —
   `state="skipped_not_smaller"`, `applied.append("never_larger")`, view не
   пишется.
3. `_explicit_view` (`always_view`, `_engine.py:574-575`) перестаёт отключать
   потолок; он сохраняет только «не применять мягкий ratio_gate 0.9»
   (`_engine.py:673-674`), т.е. `always_view` означает «публиковать при любой
   экономии ≥0%», но не «публиковать при росте».
4. Исключения потолка (без изменений): явный `--filter` (fail-closed, 3.3),
   `protected`/lossless, `redacts` (возврат к raw раскрыл бы секрет —
   research/05 §1.1③), `unsafe_source`, `cap_errors` (не откатываться на
   неограниченный raw — оставить, но потолок применять к `body`).

**Контракт/конституция.** Соответствует 2.5 и 6.3; новых полей row нет;
`processing.applied` получает два новых маркера (`addenda_dropped`,
`never_larger`) — отразить в `doc/state/11-data-formats.md` §1 и §6.

**Тесты.** `tests/test_plugins.py`, `tests/test_lifecycle_plugins.py`,
`tests/test_error_sidecars_matrix.py` (адденды сняты, но critical-строки в
sidecar), `tests/test_integrity_regressions.py` (view ≤ raw для всех
always_view-манифестов); новый сэмпл `tests/samples/small-failing-pytest/`
(`expect_view: false`).

**Документация.** `doc/state/05-plugin-engine.md` (ratio-gate/always_view),
`doc/state/11-data-formats.md`, `README.md` (принцип 6), `start.mdc`,
`CHANGELOG.md`; перегенерировать `benchmark/16-ratchet-inventory.md`
(`scripts/audit_ratchet.py`).

**DoD.** Для всех 23 манифестов с `always_view` выполняется `view.bytes ≤
stdout.bytes` либо `state="skipped_not_smaller"`; fact-recall зелёный;
`benchmark/16` не содержит отрицательных saving.

**Эффект.** −20…−35% токенов на малых выводах тестов/линтеров; исчезает
класс «view дороже raw».

**Риск.** Потеря группировки (`git/status`, `search/grep|rg` «counts-first») на
малых выводах — агент читает raw. Митигация: потолок срабатывает только при
`view > raw`; структура сохраняется на больших выводах.

---

### T2 (P0). `min_input_length` для доменов test/lint/build/pkg + семантика ratchet-гейта

**Цель.** Не строить view для коротких выводов (экономия 0%, риск роста).

**Изменения.**
1. Прописать `min_input_length` в манифестах `test/*`, `lint/*`, `build_ops/*`,
   `pkg/*` (значения подобрать по сэмплам: стартово 400 байт для test/lint,
   200 для build/pkg) — движок уже поддерживает
   (`_engine.py:417`, `_engine.py:492-502`), sidecar при этом пишется.
2. `scripts/audit_ratchet.py`: различать «view не построен намеренно»
   (`state=skipped_not_smaller` / `min_input_length`) и «view построен и хуже
   raw»; первый случай — `gate=SKIP`, а не `FAIL`.
3. `tests/test_ratchet.py`: `expect_view` в baseline уже поддерживает отсутствие
   view — добавить сэмплы малых выводов.

**Контракт/конституция.** Без изменений схемы; `min_input_length` уже в
`DEFAULT_CONFIG` и документирован (`doc/state/02-cli-config.md`).

**Тесты.** `tests/test_plugins.py` (короткий вход → `applied` содержит
`min_input_length`, sidecar есть), ratchet-сэмплы.

**Документация.** `doc/state/05-plugin-engine.md`, `doc/state/06-plugin-catalog.md`
(упомянуть пороги), `doc/state/10-testing-quality.md`, `benchmark/16-ratchet-inventory.md`.

**DoD.** Ни один сэмпл не даёт view больше raw; `SKIP`/`PASS` без `FAIL` по
причине роста.

**Эффект.** −5…−15% на коротких выводах, меньше лишних файлов `.view`.

---

### T3 (P0). Компактность inline-строки

**Цель.** Снизить фиксированные накладные расходы строки (сейчас ~625 B на
позицию и ~414 B `_meta` даже для `echo hi`).

**Изменения.**
1. `multi_cli/exec.py` (row, `exec.py:308-330`; row дубля — `exec.py:277-303`) и
   `multi_cli/cli.py` (`emit_jsonl`, `cli.py:84-105`):
   - канал с `bytes == 0` и без `tail` публикуется как `null` вместо объекта
     (экономия ~178 B на канал);
   - `cmd_executed` не публикуется, если побайтно равен `cmd`
     (экономия ~15-60 B); при rewrite — публикуется всегда;
   - `processing` не публикует `defaults_used: false` и пустой `applied: []`
     (экономия ~60 B) — **только** если принята поправка к конституции;
   - `_meta.hint`: справка `info.view_file` добавляется только когда в прогоне
     есть непустой канал (экономия ~250 B на пустых/мелких прогонах);
     длина `_meta.hint` ограничивается `hint_max_chars` (дефолт 240).
2. Обратная совместимость: `--detail full|preview`, `--expand`, хуки
   (`multi_cli/hooks.py`) и `multi-bench` читают каналы через общий аксессор
   `channel(row, name)`, который трактует `null` как «канала нет» — ввести его в
   `multi_cli/cli.py` и перевести на него потребителей.

**Контракт/конституция (T3.3 — обязательная поправка).** Изменить 4.2/4.5:
- «`cmd_executed` обязателен только при фактическом rewrite; при совпадении с
  `cmd` отсутствие означает `cmd_executed == cmd`»;
- «пустой канал (`bytes == 0`, без `tail`) публикуется как `null`; `null`
  означает „канала нет“, `bytes: 0` в объекте — „канал есть и пуст“» (уточнить
  формулировку 4.4);
- «поля со значениями по умолчанию (`applied: []`, `defaults_used: false`) могут
  отсутствовать».
Поправка вносится отдельным коммитом вместе с обновлением
`doc/state/11-data-formats.md`, `README.md`, `start.mdc`.

**Тесты.** Массовая миграция ожиданий: `tests/test_exec.py`,
`tests/test_integrity_regressions.py` (`row['stderr']['path']`),
`tests/test_ratchet.py`, `tests/test_plugins.py`, `tests/test_hooks_bench.py`,
`tests/test_bench_ab.py`; новый `tests/test_inline_compact.py`
(`null`-канал, отсутствие `cmd_executed`, лимит `_meta.hint`).

**Документация.** `doc/state/03-exec.md`, `doc/state/11-data-formats.md`,
`doc/state/09-hooks-bench.md`, `README.md`, `start.mdc`, `CHANGELOG.md`,
`doc/constitution.md` (поправка T3.3), версия — minor bump.

**DoD.** Строка `echo hi` ≤ 400 B; все потребители работают через аксессор;
`--expand`/`--detail full`/`--raw` без изменений.

**Эффект.** −15…−30% inline; точка безубыточности с ~1 КБ до ~0,6 КБ сырого
вывода на позицию.

**Риск.** Ломает сторонних потребителей, читающих `row["stderr"]["path"]`
напрямую → поэтому minor-версия + явная запись в `CHANGELOG.md` + аксессор.

---

### T4 (P0). Соответствие конституции: `hint` в каждой row + справочные рецепты

**Цель.** Закрыть расхождения 0.4 и добавить справочную информацию о «дешёвых»
флагах — строго как информацию, не как директиву (4.10–4.18).

**Изменения.**
1. Гарантировать `hint` в каждой row: дефолт из `multi_cli/hints.yml`
   (`exec.row_default: "full output: stdout.path / stderr.path"`) — в
   `exec.py` после сборки row, если `hint` пуст.
2. `hints.yml` → секция `info`: `cheap_flags_git` (`--porcelain=v1 -b`,
   `--oneline -n`, `-U0`, `--stat`), `cheap_flags_test` (`-q --tb=line`, `--lf`),
   `cheap_flags_json` (`jq -c`), `cheap_flags_progress` (`--no-progress`,
   `NO_COLOR=1`, `PAGER=cat`); подключать **только** как справочную строку,
   без императивов («доступно: …», «варианты: …»).
3. Ссылки на `batch-calls.mdc` уже переведены на `start.mdc` (файл удалён);
   осталось проверить `doc/constitution.md` 5.2.
4. Ограничить длину `hint` в row (`hint_max_chars`, дефолт 240) — обрезать по
   границе строки с маркером `…`.

**Тесты.** `tests/test_hints.py` (новые ключи, плейсхолдеры), `tests/test_exec.py`
(`hint` присутствует в каждой row), проверка отсутствия директивных формулировок
не требуется (тексты — данные), но покрытие веток — да.

**Документация.** `doc/state/02-cli-config.md` (ключи `hints.yml`),
`doc/state/11-data-formats.md`, `README.md`, `start.mdc`, `CHANGELOG.md`,
`doc/constitution.md`.

**DoD.** `hint` есть в 100% строк; конституция 4.11 выполняется буквально;
`verify_docs.py` зелёный.

---

### T5 (P1). Cap-классы вместо одного `max_output` (rtk)

**Цель.** Предсказуемые лимиты по типам сигналов вместо байтового потолка.

**Изменения.**
1. `multi_cli/config.py`: `caps: {"errors": 20, "warnings": 10, "list": 20,
   "inventory": 50}` (deep-merge через `plugins`).
2. `multi_cli/plugins/_generic.py` (`preview`, `preview_lines`,
   `stderr_floor`) и `_engine.py` (ошибки/превью): бюджет превью делится по
   классам строк; `errors.max_inline` остаётся отдельным ключом для sidecar.
3. `underflow-safe` уменьшение капа (как `reduced()` в rtk) — без отрицательных
   бюджетов.

**Контракт/конституция.** Новый ключ конфига → обязательно в
`doc/state/02-cli-config.md` и `doc/state/11-data-formats.md` §7
(`verify_docs.py` сверяет набор ключей `DEFAULT_CONFIG`).

**Тесты.** `tests/test_config.py`, `tests/test_plugins.py`,
`tests/test_error_sidecars_matrix.py`; сэмплы на каждый класс.

**Документация.** `doc/state/02-cli-config.md`, `doc/state/05-plugin-engine.md`,
`README.md`, `start.mdc`, `CHANGELOG.md`.

**DoD.** Каждый класс ограничен сверху; суммарный inline не растёт;
покрытие 100%.

**Эффект.** −10…−20% на длинных логах/списках; предсказуемость.

---

### T6 (P1). Scoring + адаптивный бюджет + контекстное окно (headroom)

**Цель.** Выбирать строки по приоритету (уровень, принадлежность к traceback,
summary), а не «первые N ошибок».

**Изменения.**
1. Новый модуль `multi_cli/plugins/_score.py` (только regex/счётчики):
   классификация строки (level: ERROR/FAIL/WARN/INFO/DEBUG/TRACE; флаги
   `in_traceback`, `in_summary`), `score = base(level) + stack_boost +
   summary_boost`, `select(lines, budget)` с контекстным окном ±N строк и
   сохранением порядка источника.
2. `multi_cli/plugins/_generic.py` (`preview`) и `_engine.py`: при превышении
   порога строк использовать `select` вместо head+tail; `always_view`-домены
   (`test/*`, `lint/*`, `build/*`) получают scoring вместо простого
   `from_marker`.
3. Консервативный dedup: нормализовать только trailing-регион (после `:`/`=`),
   сохранять префикс сообщения (иначе разные segfault-адреса схлопываются).
4. Адаптивный `k`: `compute_optimal_k(budget, scores)` — бинарный поиск по
   бюджету байт, без зависимостей.

**Контракт/конституция.** Без новых полей row; `applied` получает
`score_select`. Детерминизм обязателен (6.4): никаких timestamp/рандома,
стабильный порядок.

**Тесты.** Новый `tests/test_score.py` (классификация, бюджет, дедуп,
детерминизм), интеграция в `tests/test_plugins.py`,
`tests/test_integrity_regressions.py`; fact-recall на всех сэмплах.

**Документация.** `doc/state/05-plugin-engine.md`, `doc/state/08-symbols-rerank.md`
(соседство с BM25), `doc/state/11-data-formats.md`, `README.md`, `start.mdc`,
`CHANGELOG.md`.

**DoD.** Recall критических строк не ниже текущего (fact-recall зелёный), view
не больше raw (T1), покрытие 100%.

**Эффект.** −10…−25% view при росте полноты критических строк.

---

### T7 (P1). Traceback state machine (headroom)

**Цель.** Не резать traceback посередине и не терять chained exceptions.

**Изменения.**
1. Новый `multi_cli/plugins/_traceback.py`: границы блока — Python: конец по
   нетабулированной непустой строке после ≥1 кадра (учитывает
   `During handling of the above exception` / `The above exception was the
   direct cause`); JS: конец по строке без `at ` после последнего `at`-кадра;
   Go: блок `--- FAIL` до следующего `--- FAIL`/`PASS`.
2. Использовать в T6 (членство в traceback), в `_critical.recovery_append`
   (не дописывать половину блока) и в `errors_inline_cap` (не выбрасывать
   середину блока).

**Тесты.** `tests/test_plugins.py`, `tests/test_integrity_regressions.py`,
сэмплы `pytest-chained`, `jest-stack`, `go-fail-block`.

**Документация.** `doc/state/05-plugin-engine.md`, `doc/state/06-plugin-catalog.md`.

**DoD.** Ни один сэмпл не теряет кадр из середины traceback; fact-recall
зелёный.

---

### T8 (P1). Anchor guard + каноничные символы статусов (tokenslim)

**Цель.** Первая строка источника — координата намерения; её нельзя молча
выбросить. Символы статусов — только каноничные.

**Изменения.**
1. `_engine.py`: после `line_ops`/`state_machine`/`preview`, если первая строка
   источника отсутствует в кандидате и нет явного `--filter`/`protected`/
   lossless — prepend её и `applied.append("anchor_guard")`. Потолок T1
   применяется после восстановления якоря.
2. Аудит манифестов `git/status`, `search/*`: только каноничные XY-коды
   (`M A D R C ? U T I`) и префиксы; запрет собственных символов — проверить
   `multi_cli/plugins/git/manifests/status.yml` и `_git.py`.
3. `on_empty` — явное пустое состояние (уже есть в схеме): проверить, что
   «после чистки остался только якорь» даёт `on_empty`, а не пустой view.

**Тесты.** `tests/test_git_plugins.py`, `tests/test_plugins.py`,
`tests/test_strict_filter_matrix.py` (фильтр не возвращает якорь).

**Документация.** `doc/state/05-plugin-engine.md`, `doc/state/06-plugin-catalog.md`.

**DoD.** Якорь присутствует во всех view без явного фильтра; каноничные символы
подтверждены тестом.

---

### T9 (P2). MCP-тонкий адаптер (opt-in, stdlib-only)

**Цель.** Дать доступ к `multi-exec`/`multi-search`/`multi-bench` клиентам без
хуков и промпт-инструкций.

**Изменения.**
1. Новый `multi_cli/mcp.py`: stdio-сервер (JSON-RPC 2.0 поверх stdin/stdout,
   только stdlib), инструменты `exec_batch`, `read_files`, `search_code`,
   `expand_result` — каждый возвращает **ровно тот же JSON-Lines текст**, что и
   CLI (никакого нового формата).
2. Точка входа `multi-mcp` в `pyproject.toml [project.scripts]`; по умолчанию
   ничего не меняет в поведении CLI (opt-in, как `MULTI_CLI_HOOKS`).
3. Ограничения: без сети, без фоновых процессов, без новых зависимостей
   (конституция 2.8); ошибки протокола — fail-open в `errlog`.

**Контракт/конституция.** Новых полей вывода нет; добавление точки входа —
обновить `doc/state/01-architecture.md` §2 и `README.md`/`start.mdc`.

**Тесты.** `tests/test_mcp.py` (инициализация, tools/list, вызов, ошибка
протокола, отсутствие сети).

**Документация.** `doc/state/01-architecture.md`, `doc/state/09-hooks-bench.md`,
`README.md`, `start.mdc`, `CHANGELOG.md`.

**DoD.** `multi-mcp` работает офлайн; CLI-контракт не изменён; покрытие 100%.

---

### T10 (P2). Публичный отчёт `multi-bench` + release-гейт «≥20%»

**Цель.** Единственный честный аргумент экономии — измерение, а не процент
сжатия (research/03 §2, arXiv 2607.12161).

**Изменения.**
1. Расширить `scripts/bench_representative.py`: добавить сценарии малых выводов
   (T1/T2), always_view-домены, `null`-каналы (T3), traceback-блоки (T7).
2. Публиковать отчёт `benchmark/17-benchmark-report.md` (по образцу
   `benchmark/15-benchmark-report.md`) с разделением: raw/view токены, стоимость на
   успешную задачу, parity-гейты; **без** заявлений о проценте счёта.
3. Сделать `scripts/audit_ratchet.py` release-гейтом: подключить его как тест
   (`tests/test_ratchet_gate.py`) с правилом «новый/изменённый плагин обязан
   иметь golden и проходной сэмпл (экономия ≥20% либо обоснованный SKIP)».
4. Зафиксировать в `doc/state/10-testing-quality.md` порядок: ratchet-гейт →
   `multi-bench --ab` → `verify_docs.py`.

**Тесты.** `tests/test_bench_ab.py`, `tests/test_benchmark_diagnostics.py`,
новый `tests/test_ratchet_gate.py`.

**Документация.** `doc/state/09-hooks-bench.md`, `doc/state/10-testing-quality.md`,
`benchmark/17-benchmark-report.md`, `CHANGELOG.md`.

**DoD.** Отчёт воспроизводится одной командой офлайн; гейт ломает сборку при
регрессе плагина.

---

## 3. Порядок и зависимости

```
T4 (hint + ссылки) ──► T3 (inline-компактность, поправка конституции)
T1 (потолок view) ───► T2 (min_input_length + семантика гейта)
T1 ──► T6 (scoring) ──► T7 (traceback)
T1 ──► T8 (anchor guard)
T5 (cap-классы) ──► T6
T1,T2,T3 ──► T10 (бенч + release-гейт)
T9 (MCP) — независимо, после T3 (аксессор каналов)
```

Рекомендуемые поставки: **A = T4 + T1 + T2** (экономия и соответствие
конституции), **B = T3** (отдельный коммит с поправкой конституции и
minor-версией), **C = T5 + T6 + T7 + T8**, **D = T9 + T10**.

## 4. Гейты приёмки (каждая поставка)

```bash
PYTHONPATH=$PWD python3 -m pytest                      # 100% statements + branches
PYTHONPATH=$PWD python3 doc/state/verify_docs.py       # DOC VERIFY: OK
PYTHONPATH=$PWD python3 scripts/audit_ratchet.py       # без gate=FAIL по росту view
PYTHONPATH=$PWD python3 -m multi_cli.bench --help      # rc 0
bash ./multi-exec.sh --help ; bash ./multi-search.sh --help
```

Дополнительно: `verify_docs.py` сверяет жёстко заданные числа (51 манифест,
набор ключей `DEFAULT_CONFIG`, 64 сэмпла, реестр ratchet, 6 символьных
паттернов) — при добавлении сэмплов/ключей/манифестов обновлять и его, и
`doc/state/*`.

## 5. Ожидаемый суммарный эффект

| Уровень | Сейчас (замер) | После T1–T4 | После T5–T8 |
|---|---:|---:|---:|
| Inline батча 5 позиций | −90,1% | −92…−94% | −93…−95% |
| Малые выводы тестов/линтеров | рост до +34% (view > raw) | 0% (без view) | 0…−10% |
| Одиночная мелкая позиция | 1 041 B при raw 3 B | ~400–500 B | ~400 B |
| `multi-search` (2 паттерна) | −86% | −86…−88% | −88…−90% |

Прогноз по сессии агента: −10…−25% токенов; по счёту — −2…−6% (research/01
§A.5: доступные к сокращению компоненты ≈6% стоимости). Эти числа — оценка, а не
обязательство: проверяются только через `multi-bench --ab` (T10).

## 6. Чек-лист

- [ ] T1 потолок «view ≤ raw» + разделение body/addenda
- [ ] T2 `min_input_length` по доменам + `SKIP` в ratchet-гейте
- [ ] T3 inline-компактность + поправка конституции 4.2/4.4/4.5 + аксессор каналов
- [ ] T4 `hint` в каждой row, справочные рецепты, ссылки `start.mdc`
- [ ] T5 cap-классы в конфиге
- [ ] T6 scoring + адаптивный бюджет + консервативный dedup
- [ ] T7 traceback state machine
- [ ] T8 anchor guard + каноничные символы статусов
- [ ] T9 MCP-адаптер (opt-in, stdlib)
- [ ] T10 публичный отчёт `multi-bench` + release-гейт ≥20%
- [ ] Все поставки: pytest 100%, `verify_docs.py` OK, `audit_ratchet.py` без FAIL

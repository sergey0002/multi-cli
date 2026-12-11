# Нереализованное: движок, generic, страховки

Ниже — только требования, которых **нет в коде**. Реализованное поведение
описано в [../state/05-plugin-engine.md](../state/05-plugin-engine.md) и
[../state/11-data-formats.md](../state/11-data-formats.md).

## 1. Редактирование секретов плейсхолдерами
**Зачем:** секрет не должен попадать в публикуемый агентский контекст.
**Сейчас:** `_has_secret` переводит обработку в `protected`, но текст не
меняется — секрет остаётся в `.view` и `.stdout` (`_engine.py:43`, `453`).
**Как сделать:**
1. В `_engine.py` после определения `protected` (и до записи view) прогнать
   редактор: PEM-блоки, `AKIA[0-9A-Z]{16}`, `api_key=…`, `token=…`, `ghp_…`,
   `sk-…` → необратимые плейсхолдеры `[SEC]`, `[LLMKEY]`, `[GHTOK]`; при ≥3
   заменах добавить легенду `[multi-cli] placeholders are irreversible`.
2. Редактировать **только view**; raw spill остаётся точным (конституция 2.4),
   `cmd` не редактируется — политику зафиксировать в документации.
3. `processing.applied.append("redacted")`; ratio-gate не откатывает.
4. Тесты: секрет отсутствует в `.view`, присутствует в `.stdout`; маскирование
   не зависит от `--detail`.
**Приёмка:** `grep SECRET` не находит секрет в `.view`; fact-recall не ломается.

## 2. `handles_failure`-роутинг упавших команд
**Зачем:** ошибка в «незнакомом» формате не должна проходить через
специализированный процессор, который рассчитан на успешный вывод.
**Сейчас:** `line_ops`/`state_machine` применяются и при `exit≠0`;
`handles_failure` только исключает critical-recovery (`_engine.py:629-630`).
**Как сделать:**
1. В `_process_inner` при `row.status != "ok"` и `not manifest.handles_failure`:
   пропустить `state_machine`/`line_ops`/`chain`, оставить generic-safe
   (ansi/noise/json_compact/preview) + critical-recovery.
2. Записать `processing.applied.append("failure_generic")`.
3. Плагины, которые реально разбирают ошибки (pytest/go/jest/cargo/lint/build),
   объявляют `handles_failure: true` в манифесте.
4. Тесты: упавшая команда с манифестом без флага → view generic; с флагом →
   специализированный; sidecar в обоих случаях.
**Приёмка:** `_engine._process_inner` не вызывает `line_ops` для failed-команд
без `handles_failure`; golden-тесты не меняются.

## 3. Cap-классы сигналов
**Зачем:** предсказуемые лимиты по типу сигнала вместо одного байтового потолка.
**Сейчас:** есть только `errors.max_inline=10` и `recover_critical_lines=20`;
`cap_warnings/cap_list/cap_inventory` отсутствуют.
**Как сделать:**
1. Добавить в `DEFAULT_CONFIG` `caps = {"errors":20,"warnings":10,"list":20,
   "inventory":50}` (deep-merge с `plugins`).
2. Классифицировать строки (`ERROR/WARN`/список/инвентарь) в `_generic.py`
   и делить бюджет preview по классам; при нехватке — уменьшать каскадно без
   отрицательных бюджетов.
3. Отразить ключи в `doc/state/02-cli-config.md` и `11-data-formats.md`.
4. Тесты на каждый класс + на суммарный inline.
**Приёмка:** ни один класс не превышает cap; суммарный inline не растёт.
Детализировано в [17-economy-hardening.md](17-economy-hardening.md) (T5).

## 4. `json_compact`: удаление низкосигнальных полей
**Зачем:** JSON-ответы с trace/debug/etag-полями раздувают контекст.
**Сейчас:** `_generic.json_compact` убирает только whitespace (`_generic.py:41`).
**Как сделать:**
1. После парсинга JSON (объект/массив) удалять ключи `trace_id`, `debug_info`,
   `metadata.internal_id`, `__v`, `etag`, `request_id`, `x_request_id`,
   `correlation_id`; `null` и пустые `""`, `[]`, `{}` — на любой глубине.
2. Ограничить длину строк (>500 → `…`) и размер массивов (>32K → ведущие).
3. Работать рекурсивно, сохранять типы чисел/ключей; при любой ошибке —
   fallback к текущей whitespace-компактизации.
4. Тесты: поля удалены, значимые сохранены, валидный JSON на выходе.
**Приёмка:** `is_json(view)` истинно; `must_contain`-факты сохранены.

## 5. Preview с dual-cap строки+байты
**Зачем:** один лимит строк не ограничивает байты длинных строк.
**Сейчас:** `_generic.preview` только строчный (`_generic.py:88`).
**Как сделать:**
1. Параметры `preview_max_bytes` (класс 50 KiB) и `preview_min_lines`.
2. Считать head/tail до выполнения **обоих** лимитов; маркер
   `… X of Y lines/characters elided · full: PATH`.
3. Применять в generic-preview и `_process_read`.
4. Тесты: длинные строки/много строк; маркер содержит обе величины.
**Приёмка:** `len(view) ≤ preview_max_bytes` (кроме явных исключений).

## 6. Учёт `--raw` в метриках
**Зачем:** обход должен быть виден в `--gain`, иначе экономия завышена.
**Сейчас:** `--raw` не вызывает `plugins.process`, поэтому `append_metric` не
пишется; есть только `_meta.raw_bypass/raw_tokens` (`exec.py:206-209`).
**Как сделать:**
1. После выполнения `--cmd/--read` с `_raw` писать метрику
   `{id, plugin:"raw", state:"raw_bypass", bypassed:true, tokens_raw}`.
2. `_metrics.aggregate/gain` учитывают `bypassed` и не считают raw экономией.
3. `_meta` набора — добавить агрегат `bypassed`.
4. Тесты: `--gain` с raw показывает `bypassed > 0`, `saved` не растёт.
**Приёмка:** `_metrics.jsonl` содержит raw-запись; `gain.pct` без фиктивной
экономии.

## 7. Ratchet-гейт ≥20% на плагин
**Зачем:** новый/изменённый плагин не должен ухудшать экономию.
**Сейчас:** `test_ratchet` проверяет размер/факты/golden, но не процент;
`audit_ratchet` даёт 47/64 (см. [../../benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md)).
**Как сделать:**
1. Добавить `tests/test_ratchet_gate.py`: для каждого плагина — golden + sample
   с экономией ≥20% **или** обоснованный `SKIP` (короткий ввод/`min_input_length`/
   `always_view`).
2. «View дороже raw» — FAIL; «view не построен намеренно» — SKIP.
3. Синхронизировать с `scripts/audit_ratchet.py`.
4. Тесты/DoD — в [../../benchmark/README.md](../../benchmark/README.md).
**Приёмка:** регресс плагина ломает сборку; отчёт воспроизводим офлайн.

## 8. Дата-фильтр для произвольных команд
**Зачем:** `--since/--until` заявлены как общий атрибут.
**Сейчас:** работают только для простого `git log` и `--read` (mtime); прочие
команды отклоняются rc 2 (`exec.py:1043-1057`).
**Как сделать:**
1. Ввести в манифест `attributes.since` (regex/парсер строки лога) и применять
   постфильтр к view/stdout; для необъявленных — оставить fail-closed.
2. Показывать `filter:{expr,matched,total}` и hint.
3. Тесты: дата применяется к объявленной команде, не объявленная — rc 2.
**Приёмка:** атрибут работает там, где объявлен; поведение fail-closed
сохраняется.

## 9. Мелочи
- `min_input_length` в плане имел дефолт 100; в коде 0 (выключено). Включить
  для test/lint/build/pkg (400/200 байт) — см. [17](17-economy-hardening.md) T2.
- `wants_exit_code` в схеме манифеста отсутствует — добавить, если нужен
  плагинам, зависящим от кода возврата; иначе удалить из требований.
- `--gain` по плану читал `_metrics.jsonl` последнего прогона; в коде считается
  из текущих `rows`. Решить контракт и задокументировать.
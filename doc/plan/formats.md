# Нереализованное: поля форматов и схем

Реализованные структуры описаны в
[../state/11-data-formats.md](../state/11-data-formats.md). Ниже — только поля и
форматы, которых нет в коде.

## 1. Preview dual-cap (строки + байты)
**Сейчас:** только строчный `preview_min_lines/head/tail`.
**Как сделать:** добавить `preview_max_bytes`; считать head/tail до обоих
лимитов; маркер `… X of Y lines/characters elided · full: PATH`; применять в
generic и `_process_read`.
**Приёмка:** `len(view) ≤ preview_max_bytes`; маркер содержит обе величины.
**Детали:** [01-engine-generic.md](01-engine-generic.md) §5.

## 2. `json_compact`: низкосигнальные поля
**Сейчас:** удаляется только whitespace.
**Как сделать:** рекурсивно убирать `trace_id/debug_info/metadata.internal_id`,
`__v/etag/request_id/correlation_id`, null/пустые; строки >500 → `…`; массивы
>32K → ведущие; fallback при ошибке.
**Приёмка:** валидный JSON, значимые поля сохранены.
**Детали:** [01-engine-generic.md](01-engine-generic.md) §4.

## 3. Cap-классы в конфиге
**Сейчас:** только `errors.max_inline` и `recover_critical_lines`.
**Как сделать:** `caps = {"errors":20,"warnings":10,"list":20,"inventory":50}`;
делить бюджет preview по классам; без отрицательных значений.
**Приёмка:** каждый класс ограничен; суммарный inline не растёт.
**Детали:** [01-engine-generic.md](01-engine-generic.md) §3,
[17-economy-hardening.md](17-economy-hardening.md) T5.

## 4. `bypassed` для `--raw`
**Сейчас:** только `_meta.raw_bypass/raw_tokens`; в `_metrics` нет.
**Как сделать:** писать metric-запись `{plugin:"raw",bypassed:true,...}`;
учитывать в `aggregate/gain`.
**Приёмка:** `--gain` показывает `bypassed`; `saved` не завышается.
**Детали:** [01-engine-generic.md](01-engine-generic.md) §6.

## 5. `wants_exit_code` в схеме манифеста
**Сейчас:** отсутствует.
**Как сделать:** добавить bool-поле в `_manifest`/`_engine`, использовать в
плагинах, зависящих от кода возврата; иначе удалить из требований.
**Приёмка:** ключ валидируется и документирован (или требование снято).

## 6. `metadata.truncated` (идемпотентность)
**Сейчас:** идемпотентность через `_mc_processed`/`processing.state`.
**Как сделать:** если нужен публичный признак — добавить
`processing.truncated`/`metadata.truncated` и не обрабатывать повторно;
sinhронизировать с `--detail`.
**Приёмка:** повторная обработка не дублирует маркеры.

## 7. Семантика `attributes`
**Сейчас:** `attributes` объявляются и помечаются `attr:KEY`, но фильтрация
`--since/--until` — только `git log`/`--read`.
**Как сделать:** объявить парсеры `since/until` в манифесте; постфильтр к
view/stdout; `filter:{expr,matched,total}`; необъявленные — fail-closed.
**Приёмка:** атрибут работает у объявивших плагинов.
**Детали:** [01-engine-generic.md](01-engine-generic.md) §8,
[06-integration-metrics.md](06-integration-metrics.md) §8.
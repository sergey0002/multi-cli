# Нереализованное: релиз и приёмка (DoD)

Только пункты, не подтверждённые кодом/прогоном. Реализованное не дублируется.

## 1. Все тесты зелёные
**Сейчас:** на Python 3.14 — `1 failed, 2727 passed`:
`tests/test_plugins.py::test_json_detection_rejects_excessive_parser_nesting_without_crashing`.
**Как сделать:** ограничить глубину в `_generic.is_json` до `json.loads` (или
согласовать тест) — см.
[../bugreports/ENV-python314-json-nesting.md](../bugreports/ENV-python314-json-nesting.md).
**Приёмка:** `pytest -q` → 0 failed.

## 2. Coverage 100%
**Сейчас:** `--cov-fail-under=100` в `pyproject.toml`, но на env прогон падает до
отчёта.
**Как сделать:** закрыть п.1, прогнать `pytest` без `--no-cov`, добить
непокрытые ветки.
**Приёмка:** 100% statements+branches.

## 3. Ratchet-бейзлайны зелёные
**Сейчас:** 31/50 плагинов с проходным sample; 19 без ≥20% (см.
[../../benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md)).
**Как сделать:** закрыть пункты доменных ratchet-задач
([02](02-git.md) §10, [03](03-search-read.md) §6, [04](04-tests-lint.md) §5,
[05](05-build-ops.md) §7), включить гейт ([01](01-engine-generic.md) §7).
**Приёмка:** `scripts/audit_ratchet.py` → 50/50 или обоснованный SKIP.

## 4. Хуки установлены и проверены
**Сейчас:** нет `hooks/README.md`; интеграция `updatedInput`/`updatedToolOutput`
не реализована ([06](06-integration-metrics.md) §5).
**Приёмка:** установка по README в песочнице; отключение — ноль изменений;
команда не исполняется повторно.

## 5. Бенчмарк воспроизводим
**Сейчас:** последний прогон 39/39, но повторяемость parity не доказана
([../../benchmark/15-benchmark-report.md](../../benchmark/15-benchmark-report.md)).
**Как сделать:** прогнать `--runs 5` несколько раз, публиковать отчёт в
`benchmark/`, классифицировать различия.
**Приёмка:** стабильный результат или явно классифицированные отличия.

## 6. Внешние интеграции
**Сейчас:** SKIP для cargo/go/docker/kubectl (см.
[../../benchmark/audits/10-command-audit.md](../../benchmark/audits/10-command-audit.md)).
**Приёмка:** проверка на реальных инструментах, где они доступны; K8s-кластер по
решению пользователя не требуется.

## 7. Grep-совместимость
**Сейчас:** закрыто — оба backend PASS 64, FAIL 0. Расхождение `-w -x -o` /
`-i -w -x -o` было дефектом эталона в аудите (безномерные пустые строки
GNU grep 3.12); эталон исправлен, расхождение принято
([../bugreports/BUG-GREP-wxo.md](../bugreports/BUG-GREP-wxo.md)).
**Приёмка:** FAIL устранён или классифицирован.
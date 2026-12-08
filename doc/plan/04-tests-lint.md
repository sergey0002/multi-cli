# Нереализованное: тесты и линтеры

Реализованное — в [../state/06-plugin-catalog.md](../state/06-plugin-catalog.md)
(test, lint).

## 1. Headroom-алгоритм выбора строк
**Сейчас:** простой `state_machine` с `from_marker` + `line_ops`.
**Как сделать:**
1. Новый `_score.py`: классификация строк (`ERROR/FAIL/WARN/INFO/DEBUG/TRACE`,
   флаги `in_traceback`, `in_summary`), `score = base + stack_boost + summary_boost`,
   `select(lines, budget)` с окном ±2 и сохранением порядка.
2. Адаптивный keep-count по diversity-ratio (`0.3 + 0.7*diversity`) в пределах
   cap-классов ([01](01-engine-generic.md) §3).
3. Консервативный dedup: нормализовать только trailing-регион после `:`/`=`,
   префикс сохранять (разные адреса не схлопывать).
4. Warnings → группировка по типу (`N×DeprecationWarning: …`); coverage → одна
   строка `NN%`.
5. Тесты: классификация, бюджет, дедуп, детерминизм.
**Приёмка:** fact-recall зелёный; view ≤ raw; покрытие 100%.

## 2. Синтез SUMMARY и переформат падений
**Сейчас:** view сохраняет исходные секции.
**Как сделать:** парсить `pytest`/`go`/`jest`/`cargo` итоговые строки и блоки
падений; формировать `SUMMARY: N passed, M failed…` + `FAILED test — reason
(file:line)`; остальное отбрасывать; при незнакомом формате — fail-open.
**Приёмка:** pytest 500 тестов/2 fail → view ≤5% оригинала; имена всех падений
в view.

## 3. «0 падений/0 проблем → 1 строка»
**Сейчас:** нет; успех идёт общим pipeline.
**Как сделать:** `on_empty`/state-machine-правило для test/lint: при exit 0 и
отсутствии ошибок view = `pytest: all passed` / `lint clean`; sidecar пустой.
**Приёмка:** успешный прогон → ровно 1 строка.

## 4. Отсутствующие раннеры/линтеры
**Сейчас:** нет `mvn/gradle`, `vitest`, `pyright`, `black`.
**Как сделать:** добавить манифесты с `match.argv_prefix`, `state_machine` по
`BUILD SUCCESS/FAILED`/`FAIL`/`error`, `line_ops` группировки; golden-тесты.
**Приёмка:** диспетчеризация и golden зелёные; ratchet ≥20% или SKIP.

## 5. Ratchet: pytest −95%, ruff −87%, chained-exception
**Сейчас:** проценты не проверяются; `pytest-fail` −2.6%, `eslint` −304.9%,
`mypy` −282.1%, `tsc` −355.4%, `clippy` −195.5% — FAIL.
**Как сделать:** включить порог в ratchet-гейт; добавить сэмплы
`pytest-chained`, `jest-stack`, `go-fail-block`; два одинаковых сообщения с
разными адресами — оба в view.
**Приёмка:** нет `FAIL` по росту; chained-блоки не режутся.
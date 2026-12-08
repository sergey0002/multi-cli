# Этап 4 — Плагины тестов и линтеров

**Почему:** run-test-suite = 3–10.5% шагов (nilenso); pytest view даёт **−95%** (6 744 → 307 токенов при 2 падениях), ruff −87%, eslint −89% (Token-Saver). Упавшие шаги shell (tracebacks) — до 13% у части моделей → обработка ошибок критична.

## 4.1. Плагин `test/`

| Раннер | View-логика | Источник |
|--------|-------------|----------|
| **pytest** | state-machine: сверху `SUMMARY: N passed, M failed, X errors, Ys`; блоки падений: `test_name — AssertionError: …` + `file:line`; остальное отбрасывается; если 0 падений → 1 строка | Token-Saver (95–98%), sqz (failures-only) |
| **go test** | `ok/FAIL package` + только `--- FAIL` блоки | rtk |
| **npm test / jest / vitest** | `Tests: N passed, M failed` + failed-тесты имена; `--silent`-эквивалент (console.log из тестов → в оригинал) | Token-Saver (jest −94%) |
| **cargo test** | только `failures:` секции + итог | rtk (−94.2%) |
| **mvn/gradle** | BUILD SUCCESS/FAILED + error-блоки | sqz |

Правила:
- **Оригинал полон в spill** — view никогда не единственный источник (агент может `--expand`).
- **Errors-sidecar (C1.11):** при падении critical-строки → `<id>.errors`; view = `SUMMARY: N failed` + первые 10 → «ещё K → file» + hint на `multi-search --include "*.errors"`.
- **Критические строки:** при парсинге «не понял формат» → ratio gate отдаст оригинал (не выдумывать); иначе — `critical.py`-recovery дописывает потерянные error-строки (01).
- **Повторный прогон без изменений** → (этап 6) dedup-референс (sqz: −89%).
- Хинт при падении: «re-run only failed: pytest --lf / go test -run X / npm test -- -t name» (следующий шаг дёшев).

Алгоритм (из headroom log_compressor, research/05 §3.1 — их пайплайн, адаптированный):
1. **Скоринг строк:** level base (ERROR/FAIL=1.0, WARN≈0.5) + boost за stack-trace + boost за summary-строку — не «сначала ошибки потом лимит», а рейтинг.
2. **Адаптивный бюджет:** keep-count по «колену» кривой уникальности (упрощённо: diversity-ratio → keep-fraction `0.3+0.7·diversity`), в пределах cap-классов (01).
3. **Контекстное окно** ±2 строки вокруг каждого выбранного фрагмента — без окна агент не видит причину.
4. **Traceback state machine** (их задокументированный фикс): конец traceback — только по нетаб-непустой строке **после ≥1 кадра**; **chained exceptions** (blank-строки между cause-группами) НЕ обрывают блок; у JS — по строке без `at ` после последнего `at`-кадра.
5. **Консервативный дедуп warnings/сообщений:** нормализовать только trailing variable region (после `:`/`=`), prefix сохранять — segfault по разным адресам НЕ схлопывается в одну строку.
6. Warnings → группировка **по типу** (`warnings summary` → `N×DeprecationWarning: …`), coverage → одна строка `NN%`.

## 4.2. Плагин `lint/`

| Линтер | View |
|--------|------|
| **ruff** | `--output-format concise`-эквивалент: `path:line:col RULE message`; группировка `по RULE: N шт`; итог `N errors (4 rules)` |
| **eslint** | `-f unix --quiet`-эквивалент: только errors (+warnings по `--detail`); группировка по правилу |
| **tsc** | `--pretty false`-эквивалент: одна строка на диагностику, без ANSI-дерева |
| **mypy/pyright** | компактный `file:line: error[CODE]: msg`; итог счётчик |
| **clippy** | `--message-format short`-эквивалент |
| **prettier/black --check** | только список файлов (`--list-different`-стиль) |

Правила: «0 проблем» → 1 строка (`lint clean`); при ошибке парсера → fail-open оригинал. Хинт: «fix order: top rule first; full: --expand».

## 4.3. Форматы

View test:
```
[view by test/pytest | based_on sha256:… | original: ../t.stdout]
SUMMARY: 279 passed, 2 failed, 1 error in 14.2s
FAILED tests/test_x.py::test_a — AssertionError: assert 1 == 2 (tests/test_x.py:41)
FAILED tests/test_y.py::test_b — ...
Re-run failed only: pytest --lf | Full: --expand t
```

## Приёмка

- [ ] Ratchet: pytest 500 тестов/2 fail → view ≤ 5% оригинала (−95% порог Token-Saver).
- [ ] pytest без падений → ровно 1 строка.
- [ ] Неизвестный формат вывода раннера → `failed_fail_open`, оригинал.
- [ ] ruff 110 нарушений → ≤15% оригинала, группировка по правилам.
- [ ] Факт-тесты: имена ВСЕХ упавших тестов присутствуют в view (fact-recall).
- [ ] Chained-exception фикстура (два traceback через blank) → оба блока в view (headroom state machine).
- [ ] Дедуп: два одинаковых сообщения с разными адресами → оба присутствуют (консервативный дедуп).

# multi-cli — техническая документация (состояние кода)

Актуально для версии `3.0.0` (`multi_cli/__init__.py:5`). Документация описывает
**текущее поведение кода**, а не план развития. Каждый документ содержит ссылки
на конкретные модули и секцию «Как проверить по коду» с командами, которые
воспроизводят описанное поведение.

## Что это за проект

`multi-cli` — Python-пакет для пакетного выполнения N команд и чтений за один
вызов, с сохранением полного вывода в spill-файлы и компактной inline-сводкой
(JSON Lines). Плюс пакетный поиск (`multi-search`) с деревом результатов и
BM25-реранком. Цель — экономия контекста агента: N вызовов инструмента → один
вызов, полный вывод доступен по ссылке.

Границы продукта: **детерминированный** менеджер CLI. Никаких моделей,
эмбеддингов, tree-sitter/LSP. Только regex, счётчики, строки, sha256, stdlib
Python и внешние `rg`/`grep`/`bash`.

## Карта документов по доменам

| Домен | Файл | Код |
|-------|------|-----|
| Продукт, границы, решения | [00-product-scope.md](00-product-scope.md) | `multi_cli/__init__.py`, `plugins/*/manifests/*.yml` |
| Архитектура, установка, точки входа | [01-architecture.md](01-architecture.md) | `multi_cli/__init__.py`, `pyproject.toml`, `multi-exec.sh`, `multi-search.sh` |
| CLI-парсер, конфиг, подсказки, журнал ошибок | [02-cli-config.md](02-cli-config.md) | `cli.py`, `config.py`, `hints.py`, `errlog.py`, `hints.json` |
| `multi-exec`: команды, чтения, режимы, expand, detail | [03-exec.md](03-exec.md) | `exec.py` |
| `multi-search`: backend-ы, grep-совместимость, дерево, BM25 | [04-search.md](04-search.md) | `search.py`, `rerank.py` |
| Движок плагинов: dispatch, pre, post, страховки | [05-plugin-engine.md](05-plugin-engine.md) | `plugins/_engine.py`, `_dispatch.py`, `_manifest.py`, `_pre.py`, `_generic.py`, `_lineops.py`, `_state.py`, `_critical.py`, `_git.py` |
| Каталог плагинов (51 манифест) | [06-plugin-catalog.md](06-plugin-catalog.md) | `plugins/*/manifests/*.yml` |
| Spill-хранилище, дедуп, метрики, сессия, `multi-metrics` | [07-storage-dedup-metrics.md](07-storage-dedup-metrics.md) | `store.py`, `plugins/_dedup.py`, `plugins/_metrics.py`, `session.py`, `metrics.py` |
| Символы файла, BM25-реранкер | [08-symbols-rerank.md](08-symbols-rerank.md) | `symbols.py`, `rerank.py` |
| Хуки агентов, бенчмарк | [09-hooks-bench.md](09-hooks-bench.md) | `hooks.py`, `bench.py`, `bench_ab.py`, `bench_validation.py`, `hooks/*.sh`, `scripts/` |
| Тесты, ratchet, покрытие | [10-testing-quality.md](10-testing-quality.md) | `tests/`, `pyproject.toml` |
| Форматы данных и контракты | [11-data-formats.md](11-data-formats.md) | row/view/_meta, схема манифеста, конфиг |
| Политика пакетных вызовов агента | [12-agent-usage.md](12-agent-usage.md) | `hints.json`, `start.mdc` |
| Справочник команд/атрибутов (приёмочные случаи) | [13-reference-cases.md](13-reference-cases.md) | `scripts/smoke_reference.py` |

## Смежные каталоги

- [../plan/](../plan/README.md) — только нереализованное (самодостаточный бэклог).
- [../bugreports/](../bugreports/README.md) — фактически нерешённые дефекты (по одному файлу).
- [../../benchmark/](../../benchmark/README.md) — замеры, ratchet-инвентарь, аудиты и методология.

## Общая проверка соответствия

Автоматический верификатор документации сверяет её с кодом (счётчики манифестов,
ключи конфига, имена плагинов, константы, ссылки `file.py:LINE`):

```bash
PYTHONPATH=$PWD python3 doc/state/verify_docs.py        # DOC VERIFY: OK
```

```bash
# у всех модулей и манифестов нет несовпадений с документацией:
PYTHONPATH=$PWD python3 -m pytest -q --no-cov          # unit-тесты
PYTHONPATH=$PWD python3 -c "from multi_cli.plugins import load_manifests; \
  print(len(load_manifests()))"                         # 51 манифест
PYTHONPATH=$PWD python3 -m multi_cli.exec --help        # USAGE multi-exec, rc 0
PYTHONPATH=$PWD python3 -m multi_cli.search --help      # USAGE multi-search, rc 0
PYTHONPATH=$PWD python3 -m multi_cli.metrics --help     # USAGE multi-metrics, rc 0
```

Известное расхождение среды: тест
`tests/test_plugins.py::test_json_detection_rejects_excessive_parser_nesting_without_crashing`
падал на Python 3.14, где `json.loads` принимал вложенность глубже ожидаемой;
исправлено явным пределом глубины `_generic.MAX_JSON_DEPTH` (см.
`tests/test_generic_json.py`).

## Соглашения обозначений

- `file.py:LINE` — точная ссылка на строку в исходнике.
- «rc» — код возврата процесса.
- «spill» — файл сохранённого вывода в `cli-results/YYYY-MM-DD/`.
- `_meta` — последняя JSON-строка вывода со статистикой прогона.
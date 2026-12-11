# 10. Тесты и контроль качества

Домен: каталог `tests/`, настройки в `pyproject.toml`, ratchet-харнесс.

## 1. Конфигурация pytest (`pyproject.toml`)

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra -q --cov=multi_cli --cov-report=term-missing --cov-fail-under=100"

[tool.coverage.run]
branch = true
source = ["multi_cli"]

[tool.coverage.report]
show_missing = true
skip_covered = false
```

То есть штатный прогон требует **100% покрытия ветвей** (`--cov-fail-under=100`).
Быстрый прогон без покрытия: `pytest -q --no-cov`.

## 2. Изоляция (`tests/conftest.py`)

Автофикстура `_isolated_tmp` для каждого теста:

- `MULTI_CLI_RESULTS` → `tmp_path/spill`; `MULTI_CLI_CONFIG` →
  `tmp_path/no-config.json`; `chdir` в `tmp_path`;
- сброс кешей `config`, `hints`, `plugins` до и после.

Иные фикстуры: `cfg_factory` (создать конфиг), `sample_tree` (дерево Python-файлов
для поиска).

## 3. Тестовые файлы (56 модулей)

| Файл | Что покрывает |
|------|----------------|
| `test_cli.py` | `parse_argv`, emit, `fail`, truncate/tail |
| `test_config.py` | приоритет конфигов, `deep_merge`, `load_settings` |
| `test_hints.py` | источники hints, `hint/error_hint/info_hint` |
| `test_errlog.py` | журнал ошибок, приватная запись |
| `test_store.py` | spill, имена id, локи, снапшоты, cleanup |
| `test_search.py` | backend-ы, дерево, лимиты, фильтры, даты, count/files |
| `test_rerank.py` | токенизация, BM25, `score_stats` |
| `test_exec.py` | батч, чтения, expand, detail, таймауты, гейты (`TestGateHelpers`, `TestRowText`, `TestApplyExpect`, `TestGatesMain`) |
| `test_exec_plugins.py` | интеграция exec↔плагины |
| `test_plugins.py` | движок: pre/post, line-ops, state-machine, безопасность |
| `test_git_plugins.py` | git-плагины и lockfile-сводка |
| `test_build_ops.py` | build/pkg/gh/docker |
| `test_lifecycle_plugins.py` | жизненный цикл обработки |
| `test_grep_compat.py` | grep-совместимость аргументов |
| `test_strict_filter_matrix.py` | матрица строгого фильтра для встроенных плагинов |
| `test_error_sidecars_matrix.py` | матрица errors-sidecar для error-плагинов |
| `test_integrity_regressions.py` | регрессии целостности (крупнейший набор) |
| `test_security_regressions.py` | безопасность (маркеры, секреты, symlink) |
| `test_advanced.py` | продвинутые случаи |
| `test_ratchet.py` | ratchet-сэмплы + golden-тесты манифестов + fact-recall |
| `test_bench_ab.py` | A/B-бенч, гейты parity |
| `test_benchmark_diagnostics.py` | классификатор pytest-parity, отдельный отчёт |
| `test_hooks_bench.py` | хуки и bench, покрытие `main_entry` |
| `test_rowview.py` | проекция вывода: путевые дропы, структурные правила, `keep`, inline, relative paths, emit-метрики, compact vs full на CLI |
| `test_session.py` | детекция агента/сессии: env-матрица, payload хука, pid-fallback, `unknown` |
| `test_metrics_record.py` | запись метрик всех источников (exec cmd/read/dedup/raw/expand/symbols, search, hooks, bench), отключение метрик, `batch_id` |
| `test_metrics_report.py` | чтение метрик (новый и легаси-путь, битые строки), `summarize`, `group_by`, полнота, CLI `multi-metrics` |
| `test_store_locks.py` | стабилизация inode лока, `release_id_lock`, `_sweep_locks` |
| `test_generic_json.py` | границы `is_json`: предел вложенности, строки, фрагменты, константы |
| `test_answers.py` | контракт ответа 6.17–6.26: строители `_answers`, канонический формат |
| `test_plugin_answers.py` | `answers`/`expect_answer` по плагинам, `answer_kept_digest` |
| `test_answer_sufficiency.py` | аудит достаточности 6.20 (`audit_sufficiency.py`) |
| `test_audit_plugins.py` | аудит метаданных плагинов (`audit_plugins.py --strict`) |
| `test_plugin_base.py` | базовый класс `Plugin`, атрибуты, `transform` |
| `test_plugin_loader.py` | загрузчик builtin/drop-in, приоритеты, `shadowed`, ошибки |
| `test_plugin_assortment.py` | рейтинг/сет- покрытия ассортимента (`plugin_assortment.py`) |
| `test_pyplugin_stage.py` | стадия Python-плагина в движке, fail-open |
| `test_output_doc.py` | `OutputDoc`: строковые операции, маркеры, терминальный LF |
| `test_children.py` | `children` (§2.10.1): выбор по `when`, глубина, циклы |
| `test_passthrough.py` | pass-through 4.20: одиночная короткая команда inline |
| `test_streams.py` | атрибут `streams` (stdout/stderr/both) |
| `test_raw_info_options.py` | `raw.plugins`, `info_messages` |
| `test_manifest_golden.py` | byte-for-byte golden всех 64 манифестов (308 кейсов) |
| `test_plan26_plugins.py` | плагины плана 26: script/php/sys, `unwrap_wrappers`, усечение |
| `test_ls_la.py` | `search/ls-la`: разбор листинга, cap, ошибки |
| `test_treegroup.py` | иерархическая группировка `_treegroup` |
| `test_group_tools.py` | `tools/group.py`: группировка строк, счётчики |
| `test_table.py` | `tools/table.py`: разбор таблиц по regex |
| `test_tools_base.py` | базовые механизмы `tools/base.py` |
| `test_tools_mechanisms.py` | механизмы `tools/text.py` (head/tail, truncate, dedup) |
| `test_tokens.py` | `tokens.py`: cl100k, эвристика, кэш, бюджет |
| `test_c3_coverage.py` | C3: в пакете нет YAML/манифестов, реестр и документация согласованы |
| `test_verify_docs.py` | `scripts/verify_docs.py`: ключи конфига, YAML, устаревшие ссылки |
| `test_kilo_history_stats.py` | `kilo_history_stats.py` на синтетическом `tests/fixtures/kilo/sample.db` |
| `test_kilo_fixture_e2e.py` | e2e фикстуры Kilo (схема, redact) |
| `test_kilo_replay.py` | реплей истории Kilo: 0 тупиков, обёртки, экономия |

Дополнительно: `scripts/audit_context.py [--full]` — воспроизводимый замер
объёма вывода (байты/токены, разбивка по полям, сводка метрик);
`scripts/audit_deep.py`, `scripts/smoke_reference.py`, `scripts/audit_commands.py`,
`scripts/audit_integrations.py` работают в полном режиме (`MULTI_CLI_ROW=full`),
так как проверяют служебные поля row.

## 4. Ratchet-харнесс (`tests/test_ratchet.py`)

### 4.1 Сэмплы (`tests/samples/<name>/`)

Каждый каталог: `input.txt` и `baseline.json`. Пример `baseline.json`:

```json
{"cmd": "git status", "max_view_bytes": 4000, "expect_view": true,
 "must_contain": ["src/module_0.py"], "must_not_contain": [],
 "must_stderr_contain": [], "check_fact_recall": true}
```

`run_sample` вызывает `plugins.process` на row, собранном из `input.txt`, и
проверяет:

- `plugin` (если задан в baseline) совпадает с `processing.plugin`;
- `expect_view` — view обязателен; `max_view_bytes` — размер view не вырос;
- `must_contain` — строки/факты есть в view **или** в errors-sidecar;
- `must_not_contain` — отсутствуют в view;
- `must_stderr_contain` — присутствуют в исходном stderr;
- `check_fact_recall` — ни одна критическая строка не потеряна (view или sidecar).

Каталогов сэмплов — 81 (`tests/samples/*`), покрывают все домены плагинов и
наборы шума/ANSI/critical.

### 4.2 Golden-тесты плагинов (byte-for-byte)

Golden-тест плагинов прогоняет 308 кейсов из 64 файлов `tests/golden/manifests/*.json`
(директория сохранила историческое имя): `argv` + `input` → `view` совпадает
с зафиксированным текстом байт-в-байт, `state`/`applied`/`hint` — с эталоном.
Набор кейсов фиксирован, поэтому «пустой» проход невозможен.

### 4.3 Fact-recall

- `test_fact_recall_helper` — `_critical.missing_critical`.
- `test_fact_recall_on_samples` — для сэмплов с `check_fact_recall` проверяет
  `_critical.missing_critical_with_sidecar`.
- `test_search_plugin_keeps_every_critical_line_in_sidecar` — counts-first view
  search-плагина не теряет critical-строки молча: все они в sidecar, а view не
  получает секцию `SUMMARY` (совпадения не выдаются за ошибки).
- `missing_critical_with_sidecar` кредитует любую critical-строку оригинала,
  присутствующую в sidecar с точным кодированием `×N` (политика записи решается
  движком: для `search/*` — все строки, для успешных прогонов остальных
  плагинов — только success-диагностики); параметр `success` сохранён для
  совместимости API и кредит не сужает.
- `tests/fact_recall.py` — CLI-обёртка (`python -m tests.fact_recall ORIGIN [VIEW]
  --stderr FILE --sidecar FILE --success`), rc 0/1/2.

## 5. Реестр плагинов

`tests/ratchet_known_plugins.json` — список имён плагинов, известных ratchet.
Используется для контроля, что набор встроенных плагинов не «съехал» молча
(паритет с реестром `_pyplugin.PLUGINS`); `git/_parent` исключён — это был
шаблон наследования, а не самостоятельный плагин.

## 6. Матричные тесты

- `test_strict_filter_matrix.py` — проверяет строгий фильтр для встроенных
  вызываемых плагинов при разных источниках фильтра, успехе/ошибке и форсированном
  fail-open.
- `test_error_sidecars_matrix.py` — матрица errors-sidecar для встроенных
  test/lint/build/pkg-плагинов и CLI-dedup (пустой sidecar, режимы, raw bypass,
  ошибки I/O как исключения).

## 7. Границы JSON-парсера (Python 3.14)

`_generic.is_json` ограничивает глубину вложенности явным пределом
`MAX_JSON_DEPTH`: на Python 3.14 `json.loads` принимает вложенность 3000, а на
целевых версиях `>=3.10` парсер поднимает `RecursionError`. Раньше это давало
расхождение среды; теперь тест
`tests/test_plugins.py::test_json_detection_rejects_excessive_parser_nesting_without_crashing`
зелёный на обеих версиях.

## Как проверить по коду

```bash
# полный прогон без покрытия (быстро)
PYTHONPATH=$PWD python3 -m pytest -q --no-cov
# один домен
PYTHONPATH=$PWD python3 -m pytest -q --no-cov tests/test_ratchet.py
# golden + ratchet
PYTHONPATH=$PWD python3 -m pytest -q --no-cov tests/test_ratchet.py -k "manifest or ratchet"
# покрытие (как в CI)
PYTHONPATH=$PWD python3 -m pytest -q
PYTHONPATH=$PWD python3 -c "import json;print(len(json.load(open('tests/ratchet_known_plugins.json'))))"
ls tests/samples | wc -l
```
# 21. Реализация плана 20 без базы Kilo (декомпозиция)

**Статус:** M1–M5 выполнены (A1–A4, B1–B5, C1–C6, D1–D4, E1–E4, F1–F4);
E5 заблокирован базой Kilo · **Дата:** 2026-12-09 · **Зависимости:**
[20-plugin-tools.md](20-plugin-tools.md), [19-token-accounting.md](19-token-accounting.md),
`doc/constitution.md` 6.17–6.36.
**Граница:** всё, что **не требует** `kilo.db`. База Kilo — отдельный checkpoint
(§5), который уточняет ассортимент, но не блокирует реализацию.

## 0. Что отделяем

| Без базы Kilo (этот план) | С базой Kilo (checkpoint) |
|---|---|
| P1–P5: `OutputDoc`, `tools/`, `Table`, `Plugin`, loader, `children`, `answers`, конвертация 51 YAML → классы | финальные приоритеты семей по `calls`/`tokens` |
| ассортимент v0 на бенчмарке + research/06 | точные наборы атрибутов и их частоты |
| A/B-бенчмарк, включая ошибочные кейсы | калибровка `realized` и `original.min_raw_tokens` |
| Kilo-скрипт: redact, стабильный JSON, синтетический fixture | один прогон на реальной базе и пересборка таблицы |

Kilo **уточняет**, а не разрешает: без него реализация идёт на оценках
`benchmark/15`, `research/01`/`06` и снапшота реального использования.

## 1. Принципы

1. **Контракт — сначала, код — потом:** `OutputDoc`, атрибуты класса плагина,
   `answers`, `original`/`on_empty` зафиксированы планом 20 и конституцией.
2. **Python-only:** единственная форма плагина — класс в папке `plugin.py`;
   YAML-манифесты конвертируются в классы, YAML-DSL удаляется (решение 2026-12-09).
3. **Kilo — уточнение:** ассортимент v0 собирается без базы; v1 — после прогона.
4. **Byte-for-byte golden:** до включения новой стадии поведение не меняется.
5. **Каждая задача — тест и критерий приёмки.**
6. **Никаких trust-флагов:** полный доступ; допускается только rollback-переключатель
   в конфиге (не про доверие).

## 2. Данные, доступные без Kilo

| Источник | Что даёт | Где используем |
|---|---|---|
| `benchmark/15-benchmark-report.json` | 13 задач, raw/view по каждой; `large-read` доминирует | A/B-бенчмарк, негативные кейсы |
| `benchmark/multicli-usage-report.md` | снапшот реального использования: 296 вызовов, `net_saved`, `realized` | модель потенциала, ratchet |
| `research/01-commands-statistics.md`, `research/01b-exec-bash-git-statistics.md` | частоты команд и намерений | приоритеты семей |
| `research/06-plugin-candidates.md` | Tier A/B/C, `argv_prefix`, view, ожидания | реестр кандидатов |
| 51 YAML-манифест + `tests/samples` | источник конвертации и готовые golden-фикстуры | конвертация в классы, новые digest |
| `references/rivals/*` | механики rtk/Snip/token-saver/agentgrep/lean-ctx | сверка решений |
| синтетический fixture Kilo | маленькая SQLite-БД с `session`/`part` | e2e тест скрипта без реальной базы |

## 3. Декомпозиция

### Workstream A — контракт (P1)

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| A1 | Каркас `tools/`: `Op` (Protocol), `REGISTRY`, регистрация | `multi_cli/tools/{__init__,base}.py` | — | unit-тесты; 100% coverage | S |
| A2 | `OutputDoc`: command/attrs/text/raw_text/original/streams/exit/status/budget/settings/provenance; `tokens/chars/bytes`; запросы к тексту §2.3.1 (`grep/keep/drop/first/last/between/counts/extract/group_by/count_by/stats/sub/fit`); `replace`/`with_original`/`clear_original`/`answer`/`refuse` | `multi_cli/plugins/_doc.py` | A1 | unit-тесты; fallback `n//4` (точный счёт — план 19 T1, словарь `multi_cli/tokens/cl100k_base.tiktoken` уже добавлен); детерминизм | L |
| A3 | Интеграция в `process()`: построить `OutputDoc` из row без смены поведения; вызывать класс плагина через диспетчер | `_engine.py`, `multi_cli/plugins/_pyplugin.py` | A2 | golden byte-for-byte; существующие YAML проходят прежние тесты | M |
| A4 | Guard `plugin.max_input_bytes` → `skipped_plugin_input` | `_engine.py`, config | A3 | тест на 2 МБ raw; raw сохранён | S |

### Workstream B — таблицы и инструменты (P2)

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| B1 | `Table`: `parse/filter/sort/topk/aggregate/to_text`; детерминизм | `tools/table.py` | A1 | тест порядка колонок/tie-break/ASCII | M |
| B2 | Реестр `table.*`: вызовы из Python-плагинов (`self.table(...)`), без YAML-сахара | `tools/table.py`, `tools/base.py` | B1 | один реестр для всех плагинов | M |
| B3 | `group_files`, `stats` в токенах, перенос `_treegroup.build` в `tools/group.py` (`doc.tree`, `doc.tree_files`, `render_tree`) | `tools/group.py`, `_treegroup.py` | A2 | golden «лог → дерево/таблица»; движок и плагин используют один builder | M |
| B4 | Бенчмарк: добавить ошибочные кейсы и per-family отчёт | `scripts/bench_representative.py`, `benchmark/` | B1 | `test-fail`/`build-error` ≥ 0 | M |
| B5 | Перенос механизмов движка в `tools/` (§2.3.2): `_critical` (critical/missing_critical), `_generic` (json_compact/noise/ansi/preview), `symbols.scan_text`, BM25 из `search.py` | `tools/scan.py`, `tools/text.py`, `tools/rank.py`, источники | A1 | один код для движка и плагинов; старые вызовы — обёртки | M |

### Workstream C — плагин, загрузчик, ответы, дети (P3)

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| C1 | Базовый `Plugin`: метаданные-атрибуты (`name`, `argv_prefix`, `on_empty`, `original`, `answers`, `caption`, `capabilities`, `tests`, `children`) + `transform` + универсальный API §2.3.1 (запросы `grep/keep/drop/between/counts/group_by/stats`, рендер `render_*`, решение `verdict`, ответ `answer`/`refuse`) + переиспользование движка §2.3.2 (`critical`/`missing_critical`, `dedup`, `json_compact`, `noise`, `preview`, `relativize`, `symbols`, `rank`) | `multi_cli/plugins/_pyplugin.py`, `multi_cli/plugins/_doc.py`, `tools/` | A2 | unit-тесты; 100% coverage; валидация атрибутов | L |
| C2 | Loader: папки `plugin.py` + drop-in (`<cwd>/.multi-cli/plugins`, `~/.config/multi-cli/plugins`), приоритет, `shadowed` | `_manifest.py` | C1 | загрузка без флагов; shadowing в отчёте | M |
| C3 | **Демонтаж YAML-DSL:** `_lineops`-интерпретатор, `_state`, `builtin_data.json`, `generate_builtin_snapshot.py`, `verify_manifests.py`, YAML-ветки loader | `_lineops.py`, `_state.py`, `_manifest.py`, `scripts/`, `tests/` | C2, D1 | YAML-файлов и веток нет; набор тестов зелёный | M |
| C4 | Реализовать 6.17–6.26: `answers`, `expect_answer`, `view.format=answer`, `skipped_no_answer`, byte-gate | `_engine.py`, `rowview.py`, `_pyplugin.py` | A3 | golden ответа; ответ достаточен без stdout | L |
| C5 | `children`: `when` (`status/exit/attrs/attrs_not/streams/match/raw_match/tokens`), first/all, `default`, depth/cycle, `chain[]`, fail-open, budget; контракт документа ребёнка §2.10.1 (`text`/`raw_text`/`answer`/`budget`/`chain`, `original` не наследуется, `refuse` — терминал) | `_pyplugin.py`, `_engine.py` | C4 | тесты всех веток; контракт §2.10.1 покрыт golden; цикл/глубина — ошибка | L |
| C6 | `streams`, `match.exclude_argv`, `handles_failure` + failure-retention тест | `_dispatch.py`, `_manifest.py`, `_engine.py` | C5 | `--porcelain` пропускается; stderr читается | M |

### Workstream D — миграция и документация (P4/P5)

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| D1 | **Конвертация 51 YAML в Python-классы** по доменам (git → test → lint → build_ops → pkg → docker → gh → read/search), byte-for-byte golden; удаление YAML-файлов | `multi_cli/plugins/**`, `tests/**` | C1–C4 | 51 golden совпадают; YAML-файлов не осталось | L |
| D2 | `on_empty`-строки → `{policy: message}`; `original`-политики — атрибуты класса per-plugin | классы плагинов | C4 | `git/add` и тесты проходят | S |
| D3 | Обновить `doc/state/05`, `06`, `11`, README, CHANGELOG; `verify_docs` | docs | D1 | `verify_docs` без ошибок | M |
| D4 | Покрытие 100% новых модулей; полный набор зелёный | tests | D1 | `--cov-fail-under=100` | M |

### Workstream E — ассортимент без Kilo

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| E1 | Реестр кандидатов: семья, `argv_prefix`, attrs, caption, evidence | `research/plugin-assortment.json` | — | 51 манифест + Tier A/B покрыты | M |
| E2 | Скрипт выбора: `impact/volume/spread/risk/size`, `priority`, топ-N attrs ≥95% | `scripts/plugin_assortment.py` | E1 | работает на benchmark/research | M |
| E3 | Ассортимент v0: ранжирование без Kilo, с пометкой confidence | `benchmark/assortment-v0.md` | E2 | таблица + обоснование | S |
| E4 | Бенчмарк негативных кейсов и `original.min_raw_tokens` | `scripts/bench_representative.py` | B4 | отрицательное сжатие исправлено | M |
| E5 | **Kilo checkpoint (заблокирован):** прогон на реальной базе, пересборка v1 | `benchmark/kilo-history-stats.*` | E3, F1–F3 | v1 vs v0: дельты объяснены | M |

### Workstream F — готовность к Kilo (без базы)

| ID | Задача | Файлы | Зависит | Критерий | Размер |
|---|---|---|---|---|---|
| F1 | `--redact` по умолчанию: маскировать `token=`, `Bearer`, `api_key`, `password` | `scripts/kilo_history_stats.py` | — | тест на секретах; `--no-redact` для локального анализа | S |
| F2 | Стабильный JSON-schema для `plugin_assortment.py` | `scripts/kilo_history_stats.py` | F1 | версия схемы; обратная совместимость | S |
| F3 | Синтетический fixture Kilo + e2e без реальной базы | `tests/fixtures/kilo/*.db` | F2 | прогон на fixture = отчёт | M |
| F4 | Документация запуска и приватности | `doc/kilo-code-logs.md`, `20-examples.md` | F1 | команда и предупреждение | S |

## 4. Вехи

| Веха | Включает | Результат |
|---|---|---|
| **M1 — контракт** | A1–A4 | `OutputDoc` и tools без смены поведения |
| **M2 — таблицы** | B1–B5 | digest-таблицы и деревья, перенос механизмов движка, негативные кейсы ≥ 0 |
| **M3 — плагин** | C1, C2, C4–C6 | Python-плагины, drop-in, `answers`, дети |
| **M4 — миграция** | D1–D4, C3 | 51 YAML → классы, демонтаж DSL, docs, coverage |
| **M5 — ассортимент v0** | E1–E4 | ранжирование без Kilo |
| **M6 — Kilo checkpoint** | F1–F4, E5 | v1 на реальной базе (когда она появится) |

M1–M4 можно делать последовательно; E и F не зависят от A–D и стартуют сразу;
B — после A1/A2 (B1, B3).

## 5. Kilo checkpoint (когда появится база)

```bash
python3 scripts/kilo_history_stats.py \
  --db ~/.local/share/kilo/kilo.db --redact --progress \
  --json benchmark/kilo-history-stats.json \
  --md benchmark/kilo-history-stats.md

python3 scripts/plugin_assortment.py \
  --kilo benchmark/kilo-history-stats.json \
  --candidates research/plugin-assortment.json \
  --out benchmark/assortment-v1.md
```

Что уточняет прогон:

| Решение | Как меняется |
|---|---|
| Приоритет семей | по фактическим `calls`/`tokens`, а не по оценкам |
| Наборы атрибутов | топ-N с покрытием ≥95% реальных вызовов |
| `original.min_raw_tokens` | по распределению размеров ошибочных выводов |
| `on_empty` default | по доле пустых выводов по семьям |
| Новые кандидаты | семьи выше порога, которых нет в v0 |

Приватность: `--redact` обязателен; `benchmark/kilo-history-stats.*` в `.gitignore`;
перед публикацией — ручная проверка.

## 6. Подготовка (что сделать до кода)

- [x] Контракты зафиксированы: план 20 v4 (Python-only), §2.3.1 (универсальный API),
      §2.3.2 (проброс методов ядра + сводный реестр), §2.10.1 (документ ребёнка),
      конституция ред. 2.5.
- [x] Валидация манифестов (P0) — `c6c8f07d`, 51/51.
- [x] Kilo-скрипт и синтетический тест — `4ab3d554`.
- [x] Обновить индекс `doc/plan/README.md`.
- [x] **Снять baseline перед первым коммитом кода:** пересобрать `.venv`
      (`python3 -m venv .venv && .venv/bin/pip install -e . pytest pyyaml coverage pytest-cov`),
      прогнать полный набор, зафиксировать известные падения
      (`test_builtin_snapshot_in_sync_and_no_yaml`, `verify_docs` — 3 ключа,
      coverage 99,92% < 100, smoke A13/G3) — не чинить до D1/C3.
- [x] Демонтировать YAML-DSL (C3) — после конвертации D1; падающий
      `test_builtin_snapshot_in_sync_and_no_yaml` уходит вместе со снапшотом.
- [x] Собрать golden-фикстуры из `tests/samples` для новых digest (52 кейса).
- [x] Добавить `--redact` и JSON-schema (F1/F2).
- [x] Добавить ошибочные кейсы в бенчмарк (B4/E4).
- [x] Определить rollback-переключатель Python-стадии: конфиг-ключ (не trust);
      для drop-in реализован kill-switch `MULTI_CLI_NO_PROJECT_PLUGINS=1` из плана 20.
- [x] **Первый шаг реализации — A1** (каркас `tools/`: `Op`, `REGISTRY`), затем
      A2 (`OutputDoc` с запросами §2.3.1/§2.3.2); старт — только после явного
      подтверждения пользователя.

## 7. Риски

| Риск | Митигация |
|---|---|
| Kilo нет — приоритеты ошибочны | v0 на benchmark/research; checkpoint E5 пересобирает |
| Миграция 51 сломает golden | сначала C1/C4 (база и answers), затем домены с byte-for-byte |
| `answers` не реализован | C4 — блокер C5/D1 |
| Отрицательное сжатие на ошибках | B4/E4; `original.min_raw_tokens` |
| Приватность Kilo | F1 `--redact`, `.gitignore`, ручная проверка |
| Новые модули без покрытия | D4 `--cov-fail-under=100` |

## 8. Definition of Done

- A1–A4, B1–B5, C1–C6, D1–D4, E1–E4, F1–F4 выполнены.
- E5 заблокирован базой; критерий — v1 и объяснённые дельты.
- Полный набор тестов зелёный; coverage новых модулей 100%.
- 51 YAML конвертирован в классы byte-for-byte; YAML-DSL и файлы удалены;
  `verify_docs` зелёный.
- Ассортимент v0 и Kilo-скрипт готовы к прогону.

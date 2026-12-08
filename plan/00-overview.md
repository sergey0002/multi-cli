# План: плагины сжатия вывода для multi-cli (итоговый)

**Дата:** 2026-12-06 · **Ветка:** `arena/b4fc7ef6-multi-cli` · **Основа:** [research/](../research/README.md) (28 документов, статистика 423K реальных команд + **разбор кода: 8 конкурентов детально [05](../research/05-rivals-code-study.md), 20 репозиториев → карточки 02**) · **Граница: без моделей и эмбеддингов — детерминированный CLI-менеджер**

## Согласованные решения (квиз)

| Вопрос | Решение |
|--------|---------|
| Скорость раскатки | **Полный фронт — все этапы одной поставкой** (этапы = логические блоки, не промежуточные релизы) |
| Набор плагинов | **Полный каталог:** git, поиск, чтение, тесты, линты, сборка, пакеты, gh/CI, docker, generic |
| Перезапись команд | **Только консервативные дефолты** + отчёт «что изменено» (`cmd` vs `cmd_executed`), opt-in |
| Страховки | **Все пять:** fail-open · секреты/трейсы не трогать · «не хуже оригинала» · тесты-ratchet · метрики экономии |

## Цель и критерий успеха

Дать агенту ровно то, что нужно от команды, не засоряя контекст. **Единственный значимый критерий:** стоимость успешной задачи (cost per successful task) при неизменном/выше success rate — НЕ процент сжатия (arXiv 2607.12161, computalis). Вторичные: −70…−95% инлайна на целевых командах, метрики в `_meta.plugins`.

## Пять обязательных страховок (отзывы конкурентов)

1. **Fail-open** — ошибка плагина → сырой вывод, exit code не меняется (rtk).
2. **Safe-list** — секреты, stack traces, PEM, миграции, sha256/пути никогда не сжимаются (sqz, Token-Saver).
3. **Never-worse / ratio gate** — view не лучше оригинала → возвращаем оригинал; секреты редактируются всегда (Token-Saver).
4. **Golden-ratchet тесты** — fixture → ожидаемый view, CI падает при ухудшении (Token-Saver baselines, fact-recall tokenslim).
5. **Метрики** — `tokens_saved_est` по команде + агрегат в `_meta` (rtk gain, headroom).

Плюс из квиза: **запрет тихой перезаписи** — только безопасные дефолты, всегда с отчётом.

## Вне scope (жёсткая граница продукта)

**multi-cli — детерминированный менеджер CLI.** Никаких моделей, эмбеддингов и прочего «умного»:

| Вне scope | Почему |
|-----------|--------|
| Локальные/облачные **модели сжатия** (LLMLingua, Paritok-Ollama, headroom-Kompress, tamp-textpress) | грузят модели/сеть/прокси; tamp честно показал: verbatim-guard срабатывает на **92%** блоков с кодом — вклад LLM минимален (research/02) |
| **Эмбеддинги / векторные индексы** (CCE, paritok bge-small) | сторонние runtime + не-детерминизм; наш поиск — **BM25 (уже есть) + regex** |
| **Прокси-режимы** (rtk-proxy, headroom-proxy, tamp:7778) | другой класс продукта; мы встраиваемся в exec-вызов |
| **tree-sitter/LSP/нативные парсеры** (aider, serena, headroom-AST) | ломают zero-deps; symbols MVP — через **rg-паттерны** (06.4), не через AST |
| **Генерация изображений/прочие ML-фичи** (tamp px-render) | не про CLI-менеджер |

Допустимо в коде: **regex, счётчики, строки, файлы, sha256, stdlib Python + rg** (+ опциональный PyYAML). Всё из «Кодовых разборов» конкурентов, что попало в план, — только rule-based механики (cap-классы, state_machine в YAML, range-референсы, critical-recovery, dedup, метрики). Любое будущее предложение с «моделью/эмбеддингом» — отклоняется по этому разделу без обсуждения.

## Карта этапов (все включены в одну поставку)

| Файл этапа | Содержание | Закрывает недоработки |
|------------|------------|----------------------|
| [01-engine-generic.md](01-engine-generic.md) | Движок плагинов, generic (ANSI/шум, head+tail превью, JSON, токены), метрики, ratchet-харнесс, `--expand`, `--detail` | Н1-ядро, Н2, Н3, Н5, Н6, Н12, Н13 |
| [02-git.md](02-git.md) | git: родитель + status/diff/log/show/add-commit/push/stash | Н1 (git), Н9-хинты |
| [03-search-read.md](03-search-read.md) | grep/rg/find, чтение файлов (окно+omitted), strict-limits | Н1, Н9, Н10 (частично) |
| [04-tests-lint.md](04-tests-lint.md) | pytest/go/npm/jest/cargo, ruff/eslint/tsc/mypy/clippy | Н1 |
| [05-build-ops.md](05-build-ops.md) | сборка, пакеты, gh/CI, docker/k8s | Н1 |
| [06-integration-metrics.md](06-integration-metrics.md) | dedup sha256 (+range-референсы), поиск по spill, хуки агентов, symbols MVP (rg), token-budget, A/B-бенч | Н4, Н7, Н8, Н10, Н11 |
| [formats.md](formats.md) | Форматы: row JSON, view-файл, YAML-манифест, конфиг, метрики | — |
| [07-implementation.md](07-implementation.md) | **Аудит плана (7 исправлений) + WBS к реализации:** зависимости, задачи C1–C7 с точками интеграции в код, оценки, DoD, стратегия коммитов | — |
| [08-checklist.md](08-checklist.md) | **Чек-лист оставшегося:** иерархия C1–C7 + R (релиз), галочки по задачам — открывать вместо погружения в контекст | — |

## Каталог плагинов (полный, по измеренной частоте из research/01b)

| Плагин | Команды | View-формат | Практика-источник |
|--------|---------|-------------|-------------------|
| `git/` | status, diff, log, show, add, commit, push, stash, branch/remote | porcelain-строки, stat, oneline | Token-Saver (git −76…96%), rtk, agentgrep |
| `search/` | grep, rg, find, ls/tree | counts-first, group-by-file, cap+«сузьте» | SWE-agent (cap 50), наш BM25/дерево |
| `read/` | cat, head, tail, sed -n, nl | окно + line numbers + «omitted N» | SWE-agent viewer (100 строк) |
| `test/` | pytest, go test, npm test, jest, vitest, cargo test | только падения + сводка N passed/failed | Token-Saver (−95%), rtk |
| `lint/` | ruff, eslint, tsc, mypy, clippy | 1 строка/дефект, группировка по правилу | Token-Saver (−87…89%) |
| `build/` | npm/cargo/docker/make, curl | strip шума/прогресса, summary/error | Token-Saver (−88…99.9%), замер ANSI −25% |
| `pkg/` | pip/uv/npm install, audit | тихий режим + итог | Token-Saver (npm −99.9%) |
| `gh/` | pr/issue/run list, run view, diff | field projection `--json -q`, `--log-failed` | field-selection (Anthropic), gh best practice |
| `docker/` | ps/images/build/logs, kubectl get | `--format`-поля, `--tail` | rtk (docker/kubectl essential fields) |
| `generic/` | всё остальное | strip ANSI, head+tail preview, JSON compact | rtk/trimhook/sqz |

## Лучшие практики, взятые у конкурентов (сводка)

| Практика | Откуда | Где в плане |
|----------|--------|-------------|
| Цепочка процессоров `can_handle → ratio gate → recovery` | Token-Saver | 01 |
| Fail-open, never-worse, `bypass`, gain-метрика | rtk | 01, 06 |
| view + оригинал + `based_on: sha256`, safe-list, dedup-референсы | sqz | 01, 06 |
| Декларативные YAML-манифесты | Snip | formats |
| head 60%/tail 40% + spill-путь в маркере | trimhook | 01 |
| Cap поиска + «сузьте запрос» вместо молчаливой обрезки | SWE-agent | 03 |
| Окно чтения 100 строк + omitted-метки | SWE-agent | 03 |
| `concise/detailed` протокол, «ошибки как промпты» | Anthropic | formats, 01 |
| Golden-baselines ratchet | Token-Saver/tokenslim | 01 |
| field projection (`--json -q`, `--format`) | gh/docker/aws | 05 |
| Токен-ориентированные лимиты (bytes→tokens) | Codex issue #6426 | 01 |
| A/B: cost per successful task, не % сжатия | computalis/2607.12161 | 06 |

**Дополнительно из разбора кода ([research/05](../research/05-rivals-code-study.md), 28 заимствований):** `critical.py`-recovery («N error line(s) recovered»), `handles_failure`-роутинг failed-команд, `redacts_secrets` вне ratio-gate, cap-классы errors20/warnings10/list20/inventory50, line-операции + golden-тесты внутри манифеста, `on_empty`, `--raw`-bypass с трекингом, scoring + adaptive budget + traceback state machine (chained exceptions), lockfile-diff-сводки, rewrite-denylist (streaming/interactive/pipes/sudo), детерминизм view, `must_preserve`+parity-гейты в bench.

**Второй проход (20 репозиториев, карточки 02 дополнены):** stderr-floor ≥20% капа при объединённом превью (trimhook; `min_saving` отклонён обсуждением — решает уровень плагинов), `inject.skip_if_present` и **`state_machine` в YAML-манифесте** (snip), range-референсы `§ref:HASH:L40-80§` + TTL-окно (sqz), идемпотентная обрезка по `metadata.truncated` и dual-cap 2000 строк/50KiB/7дней (opencode), quote-aware shell-сканер для rewrite (token-saver), permission-риск PreToolUse-rewrite (trimhook → обоснование `rewrite:false`), RRF k=60 + confidence (sim50/keyword30/recency20) (context-mode/CCE), «code/paths/commands NEVER compress» (CCE/tamp — подтверждение safe-list).

## Метрики приёмки (все этапы вместе)

- `multi-bench`: ≥N задач, с/без плагинов → total tokens, tool calls, reruns, success rate, **cost/successful task**;
- ratchet: все golden-бейзлайны зелёные; `pytest --cov-fail-under=100` сохранён;
- `_meta.plugins` заполнен, `tokens_saved_est` > 0 на типовых сценариях;
- ни одного случая «агент перезапустил команду из-за view» на смоук-тестах (fail-open доказан на форсированных ошибках плагинов).

## Риски и митигации

| Риск | Митигация |
|------|-----------|
| Lossy → восстановительные циклы агента | ratio gate + safe-list + head+tail + оригинал в spill всегда |
| Перезапись команды ломает permissions агента | только консервативные дефолты, `cmd`/`cmd_executed`, opt-in |
| Дрейф качества плагинов | ratchet в CI с этапа 1 |
| Завышенные заявки | публиковать только замеренные `tokens_saved_est`, классифицировать evidence |

# 07. Готовность к реализации: аудит + WBS

> **Второй вход:** [research/05-rivals-code-study.md](../research/05-rivals-code-study.md) — установлен и разобран код 8 конкурентов (token-saver, rtk, headroom, agentgrep, paritok, tokenslim, sqz, computalis); 28 лучших решений вплетены в форматы и этапы (таблица — research/05 §9).

## Часть A. Итог финального аудита плана

Проверено против кода ветки (`d4c0c0b` + research/plan). Найдено и **исправлено в файлах плана**:

| # | Несоответствие | Риск без правки | Исправление (где) |
|---|----------------|-----------------|-------------------|
| A1 | Перезапись команды (`--porcelain`, `--no-pager`) конфликтует с `PARALLEL_ALLOW` (exec.py:22, матчит оригинал на :333) | parallel-режим ложно отклоняет `git status` → exit 2 | [01 §pre](01-engine-generic.md): rewrite строго **в `_run_cmd` после probe**; [02 п.0](02-git.md) |
| A2 | В formats rewrite был `true` при решении квиза «opt-in» | тихая перезапись по умолчанию | [formats §4](formats.md): `rewrite: false` |
| A3 | `config.load_config()` — **shallow** `dict.update` (config.py:47) | вложенные ключи `plugins/preview` не дефолтятся | [formats §4](formats.md): deep-merge в движке |
| A4 | YAML-манифесты vs «ноль зависимостей» | ломает zero-deps без PyYAML | [formats §3](formats.md): паттерн `hints.py` (yaml опционален, builtin = Python-dict) |
| A5 | `--help`=2 в exec.py:270 и search.py:254; тесты проверяют только маркер | неожиданность для `&&`-цепочек | [01 §1.5](01-engine-generic.md): правка 2 строк, тесты не ломаются |
| A6 | `cmd_executed` только при перезаписи; `view` — только для cmd | ломает предсказуемость, теряется view для `--read` | [formats §1](formats.md): всегда, view едино для read |
| A7 | Runtime-файлы (`_metrics.jsonl`, `_index.jsonl`, `*.view`) | мусор в git / нечистка | [formats §4](formats.md): внутри `cli-results/` (уже gitignored), чистка `store.cleanup` |

**Не подтвердилось / без изменений:** точка вызова движка — `_run_cmd` (exec.py:77) существует и подходит; `_run_read` (exec.py:124) — вторая точка; меты/хинты (`_meta`, `hints.hint`) совместимы; 240 тестов — аддитивные поля не ломают (A-регрессионный контракт в [01 §1.6](01-engine-generic.md)).

**Остаточные риски (приняты):** scope полного каталога (~2.5 недели) — митигация порядком WBS ниже; shallow-конфиг обходится, но `config.py` не трогаем (совместимость).

## Часть B. Зависимости и порядок разработки

```
C1 движок+generic+метрики+ratchet  ──► C2 git ──► C3 search/read ──► C4 tests/lint ──► C5 build/ops
                                      └────────────┬────────────────┘
C6a dedup+spill-search+tokens ◄── (store.spill hooks из C1)
C6b symbols ◄── C3 (rg-движок)     C7 hooks+bench ◄── C1..C5 (allowlist манифестов)
Итог: C1 → (C2…C5 параллельно-последовательно) → C6 → C7 → релиз
```

Один релиз (решение квиза), но коммиты — по C-блокам.

## Часть C. WBS (задачи с точками интеграции)

### C1. Движок + generic + метрики + ratchet — **L (3–4 дня)**
| Задача | Файлы | Интеграция в существующий код |
|--------|-------|-------------------------------|
| C1.1 Ядро: `load_plugins`, specificity-диспетчер, `process()` | **новые:** `multi_cli/plugins/__init__.py`, `_engine.py`, `_dispatch.py` | вызов из `exec._run_cmd` (после subprocess, до `store.spill` — view пишется своим файлом) |
| C1.2 Фаза pre: манифест→defaults, конфликт-флаги, `cmd_executed` | `_engine.py::rewrite()` | внутри `_run_cmd` **после** probe `PARALLEL_ALLOW` (A1) |
| C1.3 Generic: ansi_strip, noise, json_compact, preview head+tail | `plugins/generic/*.py` | там же; regex — в `safe_list` конфига |
| C1.4 Ratio gate + fail-open + safe-list + **`critical.py` recovery** + `handles_failure`-роутинг + `redacts_secrets`-exempt + cap-классы | `_engine.py`, **новые:** `plugins/critical.py` | `processing.state` в row; recovered-хвост с пометкой (research/05 §1) |
| C1.5 Метрики: `_metrics.jsonl`, `_meta.plugins`, `--gain`, `--raw`-bypass | `store.py::append_metric()` (новая функция), `exec.main` | day-dir, cleanup штатным; метрики **без содержимого** вывода |
| C1.6 Ratchet: fixtures + `test_ratchet.py` + fact-recall + `tests:` из манифестов | **новые:** `tests/samples/<plugin>/*`, `tests/baselines/*`, `tests/test_ratchet.py`, `tests/fact_recall.py` | пороги из plan (−76% git diff; ≥20% на каждый новый плагин) |
| C1.7 `--help`=0, `--expand`, `--detail`, `--raw` | `exec.py:270`, `search.py:254`, `exec.main` spec | A5 |
| C1.8 Хинты-рецепты + deep-merge settings + rewrite-denylist | `hints.yml`, `_engine.load_settings()` | A3; denylist — research/05 §1.6 |
| C1.9 Детерминизм view (DoD) + `min_input_length`/`chain`/`wants_exit_code` в схеме | `_engine`, манифест-парсер | research/05 §3 |
| C1.10 **DSL манифеста (второй проход):** `line_ops` (snip 20 actions + `dedup ×N`), `state_machine` в YAML, `inject.skip_if_present`, `stderr_floor`, `lossless`, quote-aware pre-сканер + enum Skip-отказов (без `min_saving` — решают плагины) | `_engine`, `plugins/generic/*`, манифест-парсер | research/02 «Кодовый разбор» (snip/trimhook/sqz); **граница: без моделей/эмбеддингов** (00 «Вне scope») |
| C1.11 **Errors-sidecar + каскад:** `<id>.errors` из critical-строк (всегда для error-плагинов), row `errors:{count,file}`, view: SUMMARY + первые 10 + «ещё K → file» + hint на `multi-search --include "*.errors"` | `_engine` (после critical-recovery), `store.spill` (новый суффикс), error-плагины 04/05, `formats §1` | решение обсуждения: sidecar всегда, inline ≤10, каскад hint-driven |
| C1.12 **Общие атрибуты:** `--filter "\|a\|b"` (строгий OR одним проходом, row `filter:{expr,matched,total}`), `--since/--until` (mtime/дата), `attributes:` в манифесте + проброс в плагин | `exec/search` spec, `_engine`, манифест-парсер, `formats §3/§11` | решение обсуждения: фильтр-атрибут, атрибуты плагинов |

**DoD C1:** `pytest` 240 старых + ≥40 новых зелёные, coverage 100%, 5 ratchet-пар зелёных, смоук-батч с `_meta.plugins`.

### C2. git — **M (2 дня)**
`plugins/git/{_parent,status,diff,log,show,add,commit,push,stash}.{yml,py}` по [02](02-git.md). Ratchet: status −70%, diff −76%, log −79%. Тест конфликт-флагов (`git status -s` → defaults_used:false), pager-симуляция, fail-open на `git diff HEAD~999`.

### C3. search/read — **M (2 дня)**
`plugins/search/{grep,rg,find,ls,tree}`, `plugins/read/{cat,head,tail,sed}` по [03](03-search-read.md) + `--strict-limits` в `search._apply_limits`/hint + **дерево-ранжирование по папкам** (папка: counts → топ-X файлов → ссылка; рекурсивно; формат переиспользуется для group-выводов). Ratchet: 500 совпадений → ≤30 строк view; cat 500 строк → окно 100 + omitted.

### C4. tests/lint — **M (2 дня)**
`plugins/test/{pytest,go,jest,cargo}`, `plugins/lint/{ruff,eslint,tsc,mypy}` по [04](04-tests-lint.md). State-machine парсеры — **в YAML (`state_machine`)**, Python только если не хватит. Fact-recall: все имена failed в view. Ratchet: pytest −95%, ruff −87%.

### C5. build/ops — **M (2 дня)**
`plugins/build/{npm,cargo,docker,curl}`, `plugins/pkg/{pip,npm}`, `plugins/gh/{pr,run,api}`, `plugins/docker/{ps,logs,kubectl}` по [05](05-build-ops.md). Ratchet: npm install → 1 строка; решение пользователя для `gh run list` — все запуски, а не только failed, поэтому экономия этой фикстуры не обеспечена.

### C6. Продвинутые — **L (3 дня)**
| Задача | Файлы | Интеграция |
|--------|-------|------------|
| C6.1 Dedup sha256 | `_engine` + `store.spill()` (хук: поиск в `_index.jsonl`), `dedup` в config | [06 §1](06-integration-metrics.md) |
| C6.2 `multi-search --results` | `search.py` spec + обход `cli-results/**` | реиспользовать rg-движок |
| C6.3 Токен-потолок | `_engine`: `max_output_tokens`, токен-head+tail | [06 §3](06-integration-metrics.md) |
| C6.4 `--symbols`, `--read signatures` | `search.py`, `exec._run_read` | rg-паттерны, без tree-sitter |
| C6.5 `--gain`-сводка, README-секция | `exec.main`, README | — |

### C7. Интеграция с агентами + бенч — **M (2 дня)**
`multi_cli/hooks/{claude-pre.sh,claude-post.sh,README}` (opt-in, PostToolUse-first, allowlist из манифестов) + `scripts/multi_bench.py` (методология cost/success, ≥10 задач) по [06 §5–6](06-integration-metrics.md). DoD: установка по README в песочнице работает; `hooks.enabled=false` — ничего не меняется; bench выдаёт JSON.

**Итого: ~13–16 дней ≈ 2.5 недели** (согласуется с «полный фронт» из квиза).

## Часть D. Стратегия коммитов

```
C1 feat(plugins): engine + generic + metrics + ratchet harness   (самый крупный, ревью отдельно)
C2 feat(plugins): git suite
C3 feat(plugins): search + read viewers, strict-limits
C4 feat(plugins): test + lint processors
C5 feat(plugins): build + pkg + gh + docker
C6 feat: dedup, spill-search, token budget, symbols
C7 feat: agent hooks + multi-bench
docs: plan/ + research/ (или отдельным первым коммитом)
```
Каждый коммит: `pytest` зелёный, coverage 100%, ratchet новых плагинов добавлен в том же коммите (качество не отстаёт от кода).

## Часть E. Общий Definition of Done (релиз)

- [ ] 8 файлов plan + research реализованы; недоработки Н1–Н13 закрыты (матрица в [00](00-overview.md)).
- [ ] `pytest`: старые 240 + новые, coverage **100%**, ratchet-бейзлайны всех плагинов зелёные.
- [ ] Страховки доказаны на тестах: fail-open (форс-ошибка плагина), protected (секрет/трейс), ratio-gate, `cmd` vs `cmd_executed`, parallel-whitelist не сломан.
- [ ] Метрики: `_meta.plugins`, `--gain`, `multi-bench` → cost_per_success на ≥10 задачах (с/без).
- [ ] Хуки установлены по README в песочнице; отключение — ноль изменений.
- [ ] README: каталог плагинов, форматы, честные классы evidence (без «−90% bill»).

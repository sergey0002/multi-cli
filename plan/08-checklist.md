# 08. Чек-лист: что осталось (иерархия, без погружения)

**Статус на 2026-12-06:** основные компоненты C1–C7 реализованы частично;
зелёные unit-тесты и 100% branch coverage не доказывают выполнение всех
пунктов плана. Неотмеченные пункты ниже требуют реализации или отдельной
проверки. Релиз R не готов. Подробный реальный прогон: [отчёт](09-reference-report.md).

**Баг-реестр:** [13 открытых баг-репортов/расхождений (в том числе частично исправленные)](11-bug-reports.md); [расширенный аудит](10-command-audit.md), [граничные значения](12-deep-audit.md), [матрица GNU grep](13-grep-matrix.md), [реальные интеграции](14-integration-audit.md).

**Последние проверки:** полный pytest после каждого этапа проходит с 100% branch coverage. После BUG-169, исправлений BUG-61/73 и ограничения группировки для LF-имён повторены аудит команд 126 PASS / 0 FAIL / 4 PARTIAL / 11 SKIP / 1 N/A, глубокий аудит 51 PASS, grep-матрица по 62 PASS / 2 FAIL на backend, ratchet 31/50 (rc=1; `gh/run` намеренно сохраняет все строки). Первый повтор аудита команд дал 125 PASS / 1 FAIL: S11 ожидал прежний ошибочный rc=2 при нулевом `--max-total`; проверка обновлена на rc=0, пустой inline и полный spill обоих backend, затем повтор прошёл. Интеграции ниже выполнены до BUG-152/153. После BUG-154–169, исправления BUG-64/61/73 и матриц BUG-16/61 полный pytest прошёл; strict count/files-only при отсечении бюджетом сохраняет сводку в `results_file`. Последние три бенча после BUG-169 и защиты группировки 39/39, до них после BUG-168 и BUG-167 также по 39/39; перед ними 38/39 (test-pass stdout-parity; причина отличия не доказана), три обычных бенча до BUG-163 по 39/39, перед ними два по 38/39 (stdout-parity pytest), перед ними два по 39/39, ранее 38/39 (stdout-parity pytest), ранее 37/39 (два несовпадения stdout pytest), затем пять прогонов по 39/39 и ранее 36/39 с тремя несовпадениями stdout pytest; до него пять раз по 39/39 и ранее 38/39; ранее встречались прогоны 39/39, 38/39 и 37/39; интеграции 9 PASS / 9 SKIP, GitHub I10–I14 PASS, повторный read-only `gh pr view` public JSON parity PASS, Rust/Go и kubectl пропущены. Отдельные диагностические прогоны 65/65 и 64/65: во второй пробе `test-fail` различие было только во времени итоговой строки pytest; строгий parity оставил её FAIL, прошлые несовпадения не объяснены. После восстановления окружения первый аудит команд показал 114 PASS / 1 FAIL / 22 SKIP (offline npx без локального Jest); после установки инструментов и исправления предусловия повтор 126 PASS / 0 FAIL, а отсутствие Jest проверено как SKIP. Последний smoke: 133 PASS / 2 FAIL / 3 SKIP: G3 (секреты, по решению пользователя без изменения политики) и A13 (дата для произвольной команды отклонена fail-closed вместо реализации исходного требования). Первый повтор аудита после E38 имел FAIL git/commit: новая проверка изменила общий тестовый индекс; E38 перенесена в отдельный репозиторий, повтор 122/0. Прогоны ограничены конкретными окружением и фикстурами; зелёный повтор benchmark не доказывает стабильность.

**Решения пользователя:** политику защиты секретов пока не менять; дефект G3 остаётся открытым. Для `gh run list` сохранять все запуски. Проверка на реальном Kubernetes-кластере не требуется и исключена из критериев завершения. Доступные проверки `kubectl` выполняются только на уровне клиента; поведение в кластере остаётся непроверенным и не считается блокером.

**Приоритет остатка:**
1. Защитить сохранность и безопасность, затем исправить оставшиеся расхождения поиска, включая fallback и комбинации флагов.
2. Защитить секреты: сейчас `protected` оставляет их в view и raw, см. G3.
3. Довести безопасность parallel-режима (проверка shell-синтаксиса не является песочницей) и проверить совместимость post-хука с реальным форматом вызывающего агента без повторного запуска.
4. Доработать незакрытые требования C2–C7 ниже, в т.ч. граничные случаи lockfile diff, adaptive context, strict-limits, parity-гейты и репрезентативный benchmark; подтвердить ratchet каждого плагина.
5. Проверить отсутствующие внешние утилиты и реальные эффекты атрибутов/плагинов, затем выполнить R и подготовить итоговый DoD-доклад.

**Граница (00 «Вне scope»):** никаких моделей/эмбеддингов — только regex, счётчики, sha256, stdlib + rg.

## C1. Движок + generic + страховки + метрики — L (есть открытые дефекты и неполные требования)
- [x] **C1.1 Ядро:** `multi_cli/plugins/{__init__,_engine,_dispatch}.py` — specificity-диспетчер, `process()`; вызов из `exec._run_cmd` (после subprocess, до spill)
- [ ] **C1.2 Фаза pre (rewrite):** внутри `_run_cmd` **после** probe PARALLEL_ALLOW; `inject`/`skip_if_present`; denylist (streaming/interactive/pipes/sudo/env/recursion); quote-aware сканер; enum Skip-отказов; `cd DIR &&` вне группы; `cmd`/`cmd_executed`/`applied`
- [ ] **C1.3 Generic:** ansi_strip, noise_filter, безопасная compact-сериализация JSON без потери полей/массивов, preview head+tail; проверить взаимодействие JSON с плагинами и recovery.
- [ ] **C1.4 Страховки:** fallback строгого фильтра проверен для ошибок cmd/read; sidecar команд best-effort, stderr в strict view не включается;  ratio-gate (+`redacts_secrets`-exempt), fail-open → errlog, safe-list (вкл. маркеры агентов), **`critical.py` + recovery-хвост**, `handles_failure`-роутинг, cap-классы 20/10/20/50, `min_input_length`, `chain`, идемпотентность, `--lossless`
- [ ] **C1.5 Метрики:** `_metrics.jsonl` (без содержимого), `_meta.plugins`, `multi-exec --gain` (+`economics.tiers` → $), `--raw`-bypass с трекингом
- [ ] **C1.6 Ratchet:** [инвентаризация](16-ratchet-inventory.md) — 50/50 плагинов с sample и golden, но только 31/50 имеют проходной sample ≥20% с проверкой фактов; короткий pytest sample на exit=1 не экономит место, длинный проходит порог, у grep inventory выявил 367 отсутствующих critical-строк: в этой фикстуре это реальные совпадения, содержащие слово error; успешный stdout не переносит их все в error-sidecar; новые плагины ограничены guard-тестом, прежние пробелы не закрыты; `tests/samples/<plugin>/*` (≥1 на parser), `tests/baselines/*`, `test_ratchet.py`, `fact_recall.py`, `tests:` из манифестов; gate нового плагина ≥20%
- [ ] **C1.7 CLI:** `--help`=0 (exec.py:270, search.py:254), `--expand`, `--detail`, `--raw`, `--filter "|a|b"`, `--since` (C1.12)
- [x] **C1.8** хинты-рецепты в hints.yml; deep-merge `load_settings` (config shallow!)
- [x] **C1.9** детерминизм view как DoD; поля схемы `min_input_length/chain/wants_exit_code`
- [ ] **C1.10 DSL манифеста:** `line_ops` (snip-actions + `dedup ×N`), **`state_machine` в YAML**, `on_empty`, `stderr_floor`, quote-aware/enum — без min_saving
- [ ] **C1.11 Errors-sidecar:** матрица всех 22 встроенных error-плагинов проверяет пустой sidecar, несколько режимов и dedup; raw обходит обработку, I/O может вернуть sidecar_error. Остаются row `errors:{count,file}`; view = SUMMARY + первые **10** + «ещё K → file» + hint-каскад
- [ ] **C1.12 Атрибуты:** `attributes:` в манифесте, проброс `--filter/--since` в плагин, row `filter:{expr,matched,total}`

## C2. Плагин git — M (частично, см. пункты ниже)
- [ ] `_parent.yml/py` (env-наследование, low specificity), подкоманды: status (porcelain+группировка по каталогам), diff (−U0-в-view, stat), log (oneline, нормализация: `@author`, hash 10–12 уникальный, даты `YYYY-MM-DD`), show, add/commit/push (view только после 0, confirmation-line), stash, branch/remote, blame
- [ ] lockfile-дифф → сводка (распознанные блоки; не все формы путей и операции доказаны); adaptive context (<200 строк → 1); per-file cap 100; progress-шум push/fetch вырезать; каноничные XY-символы
- [ ] Ratchet: status −70%, diff −76%, log −79%; тест конфликт-флагов; pager-симуляция; fail-open на `diff HEAD~999`; parallel-whitelist не сломан

## C3. Плагины search/read — M (частично)
- [ ] `search/{grep,rg,find,ls,tree}`: counts-first, cap+«сузить», логика «только файлы»
- [ ] **Дерево-ранжирование по папкам:** топ-X файлов по лучшему BM25 score строки (без score — по count) реализован; остаются папка всегда (count) → топ-X релевантных → ссылка «…+N files»; рекурсивно; детерминизм
- [ ] `read/{cat,head,tail,sed,nl}`: окно 100 + omitted-метки + `next offset`; бинарь → metadata-only
- [ ] `--strict-limits`; формат `tree/group` переиспользуется для group-выводов
- [ ] Ratchet: grep 500 → ≤30 строк; cat 500 → окно 100; `sed -n 41,80` → маркер `of 412`

## C4. Плагины tests/lint — M (требует проверки DoD)
- [ ] `test/{pytest,go,jest,cargo}`: state_machine YAML (FAILURES/warnings/summary), SUMMARY, re-run hint
- [ ] Алгоритм headroom: scoring строк → adaptive budget → context window ±2 → **traceback state machine (chained exceptions)** → консервативный дедуп (только trailing region) → warnings по типам
- [ ] `lint/{ruff,eslint,tsc,mypy,clippy,prettier}`: группировка по правилам, «0 проблем» → 1 строка
- [ ] errors-sidecar (C1.11) в обоих; fact-recall (все failed в view)
- [ ] Ratchet: pytest −95%, ruff −87%; фикстура chained-exception; два одинаковых сообщения с разными адресами → оба

## C5. Плагины build/ops — M (требует проверки DoD)
- [ ] `build/{npm,cargo,docker,curl}` (field projection, прогресс → summary), `pkg/{pip,npm}` (installed N), `gh/{pr,run,api}` (list сохраняет все run по решению пользователя), `docker/{ps,logs,kubectl}` (поля)
- [ ] npm install: дефолты `--no-audit --no-fund --loglevel=error` + авто-группировка лога `group` + errors-sidecar
- [ ] Ratchet: npm install → 1 строка; для gh run list пользователь выбрал все записи вместо failed-only, порог экономии для этой фикстуры не выполняется

## C6. Продвинутые — L (основные компоненты реализованы; DoD не подтверждён)
- [ ] **C6.1 Dedup:** sha256-индекс дня + **range_refs** (`{dup_of, lines:[40,80]}`) + **TTL 0.5ч** + reuse `[REF]` (не пересчитывать view) + «lossy+секрет → не индексировать»; правка файла → дифф (P2)
- [ ] **C6.2 Поиск по spill:** `multi-search --results` + каскад `--include "*.errors"`; P2: RRF/recency-ранжирование формулами
- [ ] **C6.3 Токен-бюджет:** batch JSONL ограничивается с пометкой и head/tail, но прочие пути и настоящие токены ещё не подтверждены
- [ ] **C6.4 Символы:** `--symbols`, `--read signatures` (rg-паттерны, spans; без tree-sitter)
- [ ] **C6.5** `--gain`-сводка в README, README-секции (каталог, форматы, evidence)

## C7. Интеграция с агентами + бенч — M (реализация есть; безопасность и parity не подтверждены)
- [ ] **Хуки** `multi_cli/hooks/{claude-pre,claude-post}.sh`: opt-in, PostToolUse-first, allowlist из манифестов, timeout 5s, всегда exit 0; `hooks.enabled=false` → ноль изменений
- [ ] **`multi-bench`:** добавлен opt-in A/B и 13 задач, но повторяемость и полная приёмка не доказаны; ≥10 задач, `must_preserve`-факты, parity-гейты (exit/stderr/raw/truncation), ≥60% только для больших, **cost_per_success** (baseline можно shadow-считать из raw-счётчиков)

## R. Релиз (DoD)
- [ ] 240 старых тестов без правок + новые; coverage **100%**
- [ ] Все ratchet-бейзлайны зелёные (git/pytest/npm/ansi + каждого нового плагина ≥20%)
- [ ] Страховки доказаны тестами: fail-open (форс-ошибка), protected, ratio-gate, `cmd` vs `cmd_executed`, parallel-whitelist
- [ ] `_meta.plugins` + `--gain` работают; бенч: cost/success ≥10 задач (с/без)
- [ ] Хуки установлены по README в песочнице; отключение — ноль изменений
- [ ] README: каталог плагинов, форматы, честные классы evidence; CHANGELOG: `--help`=0

---
*Детали и точки интеграции в код: [07-implementation.md](07-implementation.md) · форматы: [formats.md](formats.md) · границы: [00-overview.md](00-overview.md) «Вне scope».*

## Дополнительные проверки grep и CLI
- [x] Справочник и последовательный subprocess-прогон, включая дифференциальные проверки GNU grep.
- [ ] Исправить/согласовать расхождения X1–X5 и повторить прогон.
- [ ] Проверить доступные Docker-сценарии без сетевых и внешних изменений. `gh` и клиент `kubectl` частично проверены в отчёте 14; кластер не требуется.
- [ ] Проверять граничные случаи аргументов, качество каждого плагина и доступные среды; исчерпывающий перебор сочетаний и платформ невозможен.

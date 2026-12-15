# Changelog

## 3.5.0 — MCP-фасад multi-cli-mcp (stdio JSON-RPC), конституция 2.8 (2026-12-15)
- **`multi-cli-mcp`** (`multi_cli/mcp_server.py`, консольный скрипт): stdio JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`, notifications без ответа, стандартные коды ошибок); инструменты `exec_batch` (commands/reads/detail/timeout/cursor → `multi-exec` semantics, summary-first `{rows, meta, cursor, next_cursor, total_rows, truncated}`, бюджет `mcp.max_tokens`, хотя бы одна строка, rc2/битый JSONL → `isError`) и `expand` (spill-канал по id, `offset`, `mcp.max_bytes`/`mcp.max_tokens`, явные `truncated`/`next_offset`).
- **Конфиг:** `mcp.{max_tokens,max_bytes}` (дефолты 4000/16000) с описанием в `doc/state/02-cli-config.md` и `references/config.md` (DEFAULT_CONFIG — 35 ключей).
- **Конституция ред. 2.8:** §4.21 (MCP-фасад: протокол, `exec_batch`, `expand`, семантика; без новых форм вывода плагинов), запись в §9.
- **Документация:** `doc/state/14-mcp.md` (+ карта в README), README bullet, CHANGELOG; `.kilo`-копия references синхронизирована.
- Тесты: `tests/test_mcp_server.py` (протокол, пагинация, expand, ошибки, реальный exec через stdio; 100% покрытие модуля).

## 3.4.0 — P0 рынок: multi-cli init, публичный бенчмарк, установка (2026-12-15)
- **`multi-cli init`** (`multi_cli/agent_init.py`, консольный скрипт `multi-cli`): установка PreToolUse/PostToolUse-хуков в Claude Code `settings.json` (`--project`, `--settings PATH`, `--remove`, `--dry-run`); команда самодостаточна (`MULTI_CLI_HOOKS=1`, `PYTHONPATH`), чужие настройки сохраняются, повтор идемпотентен, запись атомарна с сохранением прав (новый файл `0600`).
- **Публичный бенчмарк** `benchmark/18-public-benchmark.{md,json}` + `scripts/bench_public.py --check/--update`: детерминированная байтовая экономия по golden-корпусу (64 плагина) против raw и head-100/tail-50 baseline (итого 80.8% saved); методика и ограничения в отчёте.
- **Установка:** README и references — `pipx install .` / `uv tool install .`; config-ключ `answer` добавлен в README-таблицу; references синхронизированы (`.kilo`-копия через `verify_docs --sync`).
- Тесты: `tests/test_agent_init.py`, `tests/test_bench_public.py`; doc/state/09 обновлён.

## 3.3.0 — гигиена документации/ассортимента и E3: строгий pytest + pipeline hint (2026-12-15)
- **E3 (исследование/аудит):** `test/pytest`/`test/pytest-module` считают `passed/failed/skipped/errors` только из одного финального terminal summary (`_answers._pytest_summary_lines`: `= … in Ns =` или `… in Ns`); несколько summary (склейка/перезапуски) → явный отказ `skipped_no_answer`; отсутствие summary без failure-заголовков при exit 0 → отказ (нельзя подтвердить «passed»); при failure-заголовках — fallback-счёт по заголовкам как раньше. `hint_ok` больше не говорит «tests: passed» без терминального отчёта. Движок добавляет справочный `pipeline:` hint для сматченного плагина с shell-пайпом (`|`/`|&`).
- **Гигиена:** `pyproject.toml` — extra `dev` (`pytest`, `pytest-cov`, `tiktoken`) для воспроизводимого запуска тестов; README обновлён.
- **`references/` синхронизированы с 3.2.0/3.3.0:** `answer.*` в конфиге, `tiktoken` как основная зависимость, `multi-metrics`/`dev` в установке, `original_only`, `processing.verdict/counts/caption`, answer-исключение ratio-gate, sidecar/fail-open, два режима safe-list, строгий pytest, путь `benchmark/multicli_usage_report.py`, исторический баннер в `planaudit.md`.
- **`research/`:** архивные баннеры в `README.md` и `02-competitors/README.md`; исправлены самопризнанные ошибки (sqz в 05 §0, snip 133 фильтра, два tokenslim, пути клонов `references/rivals/`); §10 в `06-plugin-candidates.md` помечен устаревшим (эпоха YAML).
- **`research/plugin-assortment.json`:** новый генератор `scripts/gen_plugin_assortment.py --check/--update`; 64 builtin (в т.ч. бывшие stale-кандидаты `docker/compose`, `git/grep`, `git/ls-files`, `sys/diff`, `test/unittest`), отклонён `script/python`, `saving_pct` пересчитан по golden-корпусу; кандидаты — 6 tier-a / 14 tier-b.
- **`verify_docs.py`:** проверяет `references/` (ключи `DEFAULT_CONFIG`, каталог плагинов ↔ реестр, ключевые факты) и побайтную `.kilo`-копию навыка; `--sync` обновляет копию. Убраны дубли в `audit_plugins.py`/`audit_sufficiency.py`.

## 3.2.0 — P0 комплексного аудита: конституция 2.7 и код-фиксы (2026-12-15)
- **Конституция редакция 2.7** (M1–M13 из `doc/museaudit.md`): текст норм приведён к принятым решениям и лишён внутренних противоречий — compact-проекция (относительные пути, срез `sha256`/`lines`, inline/dedup, `original`-кортеж), реестр условных полей и pre-execution/error-строк, `_meta`/`--help`, единая формула SUMMARY-секции и исключения sidecar, два режима safe-list, составы slug (`gh/api`, `locations` deprecated, подформы `--name-only`/blame/status, успешный `script_result`), `where: none` + `answer.where_max_bytes`, обязательные пути `verdict/counts`, политики `original` (`on_error`, `{policy,min_raw_tokens}`), `on_empty`, `caption` в полном row, kill-switch §6.36, честный §2.8 (tiktoken), ASCII English только для служебного текста (§8.4).
- **Код-фиксы (F1–F8):** sidecar пишется на `skipped_plugin_input` и read fail-open; dedup-строки сохраняют `processing.verdict/counts` источника; единый `tokens.count` в `_doc.estimate_tokens`/пороге `original`; пороги `answer.{max_items,where_max_bytes}` — в конфиге (`answer.max_lines` уже было); строка `where` в answer-view не усекается; `refuse`/`skipped_plugin_input` добавляют hint с дешёвой альтернативой; `on_empty: original` и `original: only` дают `state=original_only` без пустого view; `processing.caption` публикуется в полном row и скрыт в compact; `_inline_text` не читает заведомо большие spill; `hints.json`/`format_args` — ASCII English; README уточняет зависимость `tiktoken`.
- Тесты: 3750+, покрытие 100%; golden перегенерированы (refuse-hint), новые тесты `tests/test_p0_audit_fixes.py` и расширения `test_plugins.py`/`test_pyplugin_stage.py`.

## Не выпущено — аудит по конституции: пакет исправлений (2026-12-11)
- **Ответы билдеров (§6.18/§6.20):** pytest больше не считает заголовок coverage-секции падением (fallback по заголовкам — только без итоговой строки; coverage-gate — `errors=1` с причиной в items); `change_set` учитывает R/C/T/U (unmerged — отдельным счётчиком); cargo-test суммирует все бинари, go-test без `-v` считает пакеты, unittest не двоит skipped, node-test понимает spec-репортёр; warnings выведены из `skipped` в необязательный ключ `warnings`; группировка — по убыванию счётчика, затем по пути; `where` публикуется при любому усечению; http 500 при exit 0 — `verdict: failed`.
- **Движок (§2.5/§6.9/§6.14/§6.19/§6.23):** падение `transform()` — журнал + `failed_fail_open`; read/NUL sidecar; нейтрализация маркеров в JSON- и answer-view; лимиты ответа 20/40 для всех slug, кап значения 120 (кроме `where`); verdict на путях replace/on_empty; `on_empty: warn` даёт пустой view, refuse — `skipped_no_answer`, original-only — `original_only`; hint_ok не выбирается на refusal-состояниях; skip-пути плагина (lossless/protected/...) санкционированы §6.24 редакцией 2.6.
- **Rewrite/загрузчик (§2.2/§6.6/§6.36):** defaults/env не применяются к shell-обёрткам `bash -c '…'`; env квотируется; `inject` подключён в pre_rewrite; валидация плагинов: неизвестные атрибуты, закрытые списки `answers`/`view_format`/политик, caption; отчёт загрузки (`shadowed`/ошибки) сохраняется и пишется в журнал.
- **Проекция/exec/search/metrics (§4):** drop-правила `original`/`groups`, фиксированный порядок ключей row (§8.1), passthrough-канал `{text, bytes}` и guard от затирания `skipped_no_answer`, обязательные поля lock/read строк, rc 1 при processing-ошибках и `verdict: failed`, search через проекцию (без нулевых счётчиков и `truncated:false`), metrics `_meta.hint` и полный кортеж артефакта, footer бюджета сохраняет `hint`/`failed`.
- **Конституция редакция 2.6:** перечисления (§4.2/§4.4), §2.5 diagnostic-prefix, §2.8 исключение tiktoken (основная зависимость; extra `[tokens]` — совместимость), §6.1 php/build_ops, §6.8 внешние golden (+`expect_verdict`), §6.13 условная SUMMARY, §6.17/§6.18 locations и составы slug, §6.19 where без капа значения, §6.24 явно запрошенные режимы, §7 путь verify_docs.
- **Hint-корпус:** все подсказки плагинов, `hints.json`, движка, search/exec/metrics переведены в ASCII English reference style (§8.4/§4.10); golden перегенерированы.
- **Аудит-инструменты:** `audit_plugins` — non-null `expect_answer`/`expect_verdict`, I/O по всему модулю, ASCII/директивы hint, синхронизация ratchet/golden в обе стороны; `audit_sufficiency` — честность полноты CASES, passthrough через exec-слой, убрана зашитая таблица исправлений; `verify_docs` — под-ключи конфига, версия, перечисления §4.4, ключи hints.json.
- **Достаточность без полного чтения (§1.2.1):** `processing.counts` в row у всех отвечающих плагинов; pytest/jest/go — один item на падение; при усечении hint ведёт в failures-sidecar, а `where.errors` указывает на sidecar; успешный generic-скрипт — content-delivery digest независимо от слов error/failed в данных.
- Версия: 3.0.0 → 3.1.0. Отчёт аудита — `doc/audit/2026-12-11-deep-audit.md`.

## Не выпущено — план 26: плагины по реальной истории Kilo (T00–T25)
- Реализованы T00.1–T00.6 (wrapper-aware dispatch), T01–T13 и T20–T25: `unwrap_wrappers` разворачивает `cd … &&`, `env`, `VAR=value`, `timeout`, `nohup`, `exec`, `nice`, `bash -c` для матчинга (`applied: unwrap:<wrapper>`), не меняя исполняемую команду; `normalize_tokens` больше не портит bare-присваивания (`P=/path`).
- Новые плагины: `script/{python-file,bash-file,pwsh-file}`, `php`, `sys/{wc,ps,diff}`, `test/{unittest,node-test}`, `docker/{exec,compose}`, `git/{grep,ls-files}`; ответы `script_result`, `verdict_failures`, `inventory` доведены до контракта 6.17–6.37 (D4: `read/*`, `gh/api`, `search/*`, `git/grep`, `git/ls-files` — `answers: none`).
- Движок: усечённый view (`… [N lines omitted]`/`omitted:`) теперь оставляет в `hint` ссылку `полный вывод: <stdout.path>` (включая generic-строки), чтобы модель не оставалась без оригинала; `_view_truncated` скрыт compact-проекцией.
- Golden расширен до 308 кейсов в 64 манифестах; `gen_plugin_golden.py --check/--update` — источник истины. Каталог — `doc/state/06-plugin-catalog.md` (64 класса).

## Не выпущено — реплей истории Kilo: инвариант «без тупиков» и экономия
- `scripts/kilo_replay.py`: 41 222 уникальных команды из `benchmark/kilo-history-stats.json`, синтетические выводы реальных форм и размеров (сырых выводов в репозитории нет), 12 вариаций на топ-2000 команд (обёртки, пайпы, `2>&1`, `|| true`, падение, пустой вывод) — 63 829 прогонов.
- Аудит пяти сценариев тупика (план 26 §0.1): пустой успех, падение без причины, отказ без оригинала, `skipped_no_answer` без hint, усечение без ссылки. Результат: **0 тупиков**, `wrapper_mismatch` = 0.
- Экономия: raw 73 319 516 → published 40 854 933 токенов (**−44.3%**) на прогоне; оценка на всю историю — 12 142 773 из 28 381 705 токенов (**42.8%**), именованными плагинами покрыто 55.1%.
- Отчёты: `benchmark/17-kilo-replay.{md,json}`; тесты-гейты — `tests/test_kilo_replay.py`; найденные тупики движка исправлены (см. выше).


## Не выпущено — exec: понятная ошибка для `--require ''`
- Ошибка значения `--require/--expect/--expect-re` больше не выдаёт подсказку от `--input` («--input unreadable…»): `_parse_gates` и `_load_items` разведены по разным `try`, флаговые ошибки получают hint `bad_gate` с форматом `ID=DEP[,DEP]`.
- Починен шаблон `bad_input` в `hints.json`: фигурные скобки `{id,cmd}`/`{id,file,offset,limit}` не были экранированы, `str.format` падал по `KeyError`, и `{error}` оставался неподставленным (выводился литералом).
- Пустое значение флага показывается явно: `--require needs ID=value, got: ''` вместо `got: ` с невидимым пустым аргументом.

## Не выпущено — bench: явный preflight вместо «потери фактов»
- `scripts/bench_representative.py`: если в интерпретаторе нет `pytest` (или нет `git`), скрипт сразу завершается с rc 2 и понятным сообщением вместо 33/45 «пропавших фактов» — так выглядит запуск через системный `python3` без venv. Для прогона: `.venv/bin/python scripts/bench_representative.py --runs 3`.

## Не выпущено — тишина без extra `[tokens]`
- `multi_cli/tokens.py`: отсутствие `tiktoken` (extra `multi-cli[tokens]` не установлен) — штатный режим по конституции 2.8, больше не печатает warning в stderr на каждом вызове; `source()` по-прежнему `"heuristic"`, причина доступна в `tokens.error()`. Warning остаётся для битого файла рангов и для явно заданного `MULTI_CLI_TOKENIZER`, который не удалось загрузить.

## Не выпущено — плагин `ls -la` (search/ls-la)
- Новый встроенный плагин `search/ls-la` (`multi_cli/plugins/search/ls-la/plugin.py`), `argv_prefix = ("ls", "-la")`: длинный листинг разбирается в компактный ответ `answers: inventory` — `entries/dirs/files/links/hidden/bytes/blocks` + имена (каталог `name/`, файл `name size`, `link -> target`), без колонок прав/владельца/даты.
- Ответ достаточен без чтения `stdout` (6.20): счётчики и имена в view, `verdict` в `processing.verdict`; ошибки stderr (`cannot open directory`, `Permission denied`, …) → `verdict: failed` и строки ошибки в view; пустой каталог → `verdict: empty`; неизвестный формат листинга → fallback по строкам, чтобы имена не терялись.
- Лимит 200 записей с явным маркером `... N entries omitted ...`; при усечении/ошибке/большом источнике ответ содержит `where.full` (6.37). ANSI-коды срезаются до разбора; device-файлы (`major, minor`) не считаются байтами.
- Контракт: `caption`, `on_empty: warn`, `streams: both`, `handles_failure: true`, golden `tests/golden/manifests/search__ls-la.json` (3 формы), ratchet-сэмпл `tests/samples/ls-la-long` (90,4% экономии, gate PASS), кейс в `audit_sufficiency.py`; тесты — `tests/test_ls_la.py`.
- Исправление регрессии плана 19: `row.inline_max_bytes` больше не считается «явно заданным» из дефолтов (убран из `DEFAULT_CONFIG`/`DEFAULT_ROW`), поэтому warning о deprecated-ключе не печатается на каждом запуске.
- Документация: README, `references/plugins.md`, `doc/state/06-plugin-catalog.md`, `00-product-scope.md`, `13-reference-cases.md` (E8 → `search/ls-la`).

## Не выпущено — план 19: токен-учёт (T1–T6)
- **`multi_cli/tokens.py`** — источник истины по токенам: `count(text, sha256)`, `source()` (`"tiktoken"` | `"heuristic"`), `error()`, `truncate(text, limit, marker)`. Ранги `cl100k_base` лежат в пакете (`multi_cli/tokens/cl100k_base.tiktoken`, SHA256 проверяется при загрузке), сеть при работе не нужна; загрузка ленивая, один раз на процесс, счёт кэшируется по sha256 spill'а.
- **Зависимости (конституция 2.8):** `tiktoken` — только optional extra `multi-cli[tokens]`; без него (или при `MULTI_CLI_TOKENIZER=heuristic`) работает эвристика `bytes // 4`. Битый/чужой файл рангов и отсутствие extra → warning в stderr + fallback, не падение.
- **T3, метрики:** в записях `row`/`emit`/`batch`/`search`/`hook`/`bench` добавлены `tokens_count` (точный счёт), `tokens_source`; legacy-поля `tokens_est`/`tokens_baseline`/`tokens_emitted`/`bytes_*` сохранены — старые `_metrics.jsonl` читаются, новые поля добавлены, а не заменены. `--gain` и `emitted_gain` считают экономию по точному счёту и печатают `source`. `summarize` (`multi-metrics`) добавил `tokens_count_baseline`, `tokens_count_emitted`, `net_saved_count`, `tokens_exact_records`, `tokens_source`.
- **T4, конфиг:** новые ключи `min_input_tokens`, `truncate_line_tokens`, `row.inline_max_tokens`; устаревшие `min_input_length`, `truncate_line`, `row.inline_max_bytes` продолжают работать (значение пересчитывается `//4`), приоритет у `*_tokens`, при использовании — однократный warning. `verify_docs` проверяет пометку «устарел»; `DEFAULT_CONFIG` — 33 ключа.
- **T5, токен-бюджет:** `max_output_tokens` режет вывод по **точному** числу токенов (`emit_budget_jsonl(..., max_tokens=…)`), а не по `tokens × 4` байт; байтовый `max_output` остаётся внешним физическим cap'ом. 8000 токенов — это 8000, а не 10–13K.
- **T6, бенчмарк:** `multi-bench` (tasks и `--ab`) считает `tokens_raw`/`tokens_used` точно и печатает `tokens_source`; исторические сравнения — по `tokens_est`.
- **Документация:** README (установка `[tokens]`, метрики, токен-бюджет, таблица ключей), `doc/state/02-cli-config.md`, `references/config.md`/`output.md`, статус плана 19 и `doc/plan/23-next-steps.md`. Тесты — `tests/test_tokens.py` (golden-счёты, детерминизм, fallback, приоритет конфига, точный бюджет).
- **Бенчмарк/аудит (T6):** `benchmark/15-benchmark-report.{json,md}` пересчитан в точных токенах (45/45; raw 73 629, view 7 434, cost/success 165,2; `tokens_source: tiktoken`); `scripts/audit_ratchet.py` починен (`_pyplugin.reset()` вместо удалённого `reset_plugins()`) и снова запускается.

## Не выпущено — research: клоны конкурентов вне ветки
- `references/rivals/` больше не отслеживается: 15 696 файлов удалены из индекса (`git rm --cached`), каталог в `.gitignore`; локальные клоны (12 проектов, 350 МБ с `.git`) остаются на диске для разбора кода.
- `research/02-competitors/SOURCES.md` — карта клонов: репозиторий, commit, дата, язык, размер и «где смотреть» для каждого проекта; обновление/пересоздание клона — командами из карточки.
- Поиск: `references/rivals/` исключён из `multi-search` (`EXCLUDE_GLOBS` + path-фильтр grep-fallback), чтобы 257 МБ чужого кода не попадали в выдачу; обновлены README, `doc/state/04-search.md` и skill.

## Не выпущено — аудит достаточности ответов плагинов (6.20)
- Новый аудит `scripts/audit_sufficiency.py` (`--strict`, `--json`): 50 плагинов × репрезентативный вывод + 4 адверсариальных случая (pipeline без exit-кода, ошибка только в stderr, длинный путь); проверяет, что решающие факты (verdict, счётчики, пути, ошибки, ключевые строки) извлекаются из `row` + `view` без чтения `stdout.path` и повтора команды, и что `where` не публикуется лишний раз (6.37). Отчёт — `doc/audit/2026-12-10-answer-sufficiency.md`; тесты — `tests/test_answer_sufficiency.py`.
- `verdict_failures`: при pipeline без итоговой строки (exit скрыт) падения берутся из заголовков `____ test ____`/`FAILED`/`FAIL` — вердикт больше не `ok` при провале (pytest, jest).
- `_engine`: `verdict` публикуется в `processing.verdict` строки даже тогда, когда компактнее оказался digest (`answer_kept_digest`) — решение видно из row без чтения view; конституция 6.20 дополнена.
- `_answers`: дедуп `items`; при провале без items — строки ошибок (`_error_lines`, ≤200, без шума progress-строк); `git diff` — per-file `+N -M`; `git status` — строка `## branch…` в items; `blame`/окна — counts `{"lines": N}`; `http_result` — превью тела; `where` только при усечении или большом источнике (короткий вывод не раздувается абсолютными путями).
- `audit_plugins.py`: новое правило `6.20 sufficiency` — answer-кейс с `verdict`/`counts` либо непустой digest; провал с непустым `exit` обязан содержать причину (`item:`/`verdict: failed`).
- Compact-проекция (6.37): если `view` содержит все строки инлайн-канала (`stdout`/`stderr`), публикуется одна форма — более компактная; раньше маленький ответ публиковался вместе с тем же текстом канала.
- `stderr_diagnostics`: строки stderr не вставляются повторно, если они уже в тексте плагина (`streams="both"`), — добавляются только отсутствующие строки (cargo-build/clippy не дублировали ошибку).
- Golden перегенерирован через `scripts/gen_plugin_golden.py --update`: `large`-кейсы наследуют exit/stderr базового кейса, дубликаты items убраны.

## Не выпущено — план 22: реализация P0–P4
- **P0.1 pass-through 4.20**: ключи `passthrough.{enabled,max_bytes,single_position_only,keep_spill,ansi,safe_list}` (всего 31 ключ `DEFAULT_CONFIG`), валидация в `exec.py` (rc 2), одиночная короткая команда без digest публикуется inline (`stdout.text`, `processing.state=passthrough_inline`), spill сохраняется; `_inline_text` (NUL/UTF-8/secret guard), `ansi_strip`, safe-list; `--raw`/`--filter`/`--row full` отключают. Тесты `tests/test_passthrough.py`.
- **P0.2**: `_meta.hint` больше не рекламирует `stdout.path`; подсказка `view_file` добавляется, только если осталась строка с путём без текста/view (6.37).
- **P0.3**: `hint_ok` без пути у `build/curl`, `build/docker-build`, `build/npm-i`, `build/npm-install`, `gh/run-view`, `git/diff`; audit `6.37 hint-link` = 0.
- **P1.1–P1.4**: `caption` у 50 плагинов (ASCII ≤80); golden `git___parent.json` удалён; `scripts/gen_plugin_golden.py --check/--update` (D6) — источник истины, пути/id нормализуются; golden расширен до ≥4 форм на плагин (успех/пусто/большой/провал), `expect_answer` для answer-кейсов.
- **P2.1–P2.3**: контракт ответа 6.17–6.26 реализован централизованно (`multi_cli/plugins/_answers.py`): `verdict_failures`, `change_set`, `history`, `ref_list`, `push_result`, `commit_result`, `locations`, `inventory`, `http_result`; ответ строит движок по `raw_text`/`stderr_text`, отказ → `skipped_no_answer` (6.24). `answers` объявлен у 39 плагинов; `read/*`, `gh/api`, `search/*` — законные исключения (D4: content delivery / группы совпадений).
- **6.23 уточнён**: ответ публикуется, если он не больше источника и не проигрывает digest'у по содержанию (усечение длинных путей/URL → остаётся digest).
- **P4.1–P4.3**: явный `on_empty` у всех 50 плагинов, `handles_failure`/`streams` по матрице §4 плана 22.
- Аудит: `scripts/audit_plugins.py --strict` = 0 (69 info: 11 `answers: none`, 50 `tests`-attr, 8 HF); ratchet-бейзлайны обновлены под answer-view (`expect_view: false` для маленьких выводов, где ответ больше источника).

## Не выпущено — аудит плагинов и план 22 (6.37)
- Проведён строгий аудит 50 встроенных плагинов (`scripts/audit_plugins.py`, отчёт `doc/audit/2026-12-10-plugins.md`): `answers`/`expect_answer` отсутствуют у всех, `caption` — у всех, golden — 1 форма на плагин, 12 плагинов рекламируют `stdout.path` в подсказках, pass-through 4.20 не реализован.
- Конституция: добавлено **6.37** «Ссылка на вывод — только по необходимости»: compact-проекция и подсказки не рекламируют `stdout.path`/`view.path`, если ответ самодостаточен; внутренний row хранит канал целиком (4.5).
- План исправлений — `doc/plan/22-plugin-hardening.md` v2 (аудит плана, spec 50 плагинов, P0–P5: pass-through 4.20, условный `_meta.hint`, `caption`, контракт ответа 6.17–6.26, матрица golden, safety S1–S12/effectiveness E1–E8, `on_empty`/`handles_failure`/`streams`).

## Не выпущено — план 21: ассортимент v0 и Kilo-checkpoint (E1–E4, F1–F4)
- Реестр кандидатов `research/plugin-assortment.json`: 50 встроенных классов + 10 Tier A + 16 Tier B (семья, `argv_prefix`, attrs, caption, evidence).
- `scripts/plugin_assortment.py`: детерминированный рейтинг `priority = 100*(0.45*impact + 0.30*volume + 0.15*spread − 0.05*risk − 0.05*size)` и жадный set-cover атрибутов до 95% массы; `--kilo`, `--candidates`, `--out`, `--json`; проверка схемы реестра и Kilo-отчёта (обратная совместимость: отчёт без версии считается версией 1).
- Ассортимент v0 — `benchmark/assortment-v0.md` (без истории Kilo, с уверенностью `high/medium/low`).
- Бенчмарк E4: добавлены `test-fail-large` и `shell-error`, отчёт `error_cases` требует неотрицательной экономии; замер гейта `original.min_raw_tokens` (малый вывод — без `original`, крупный — ссылка на spill).
- `scripts/kilo_history_stats.py`: `--redact` по умолчанию (`Bearer`, `token=`, `api_key=`, `password=`, `--password …` → `<REDACTED>`), `--no-redact` для локального анализа, `--schema` и `schema_version` в JSON; e2e на синтетическом `tests/fixtures/kilo/sample.db`.
- Rollback drop-in: `MULTI_CLI_NO_PROJECT_PLUGINS=1` отключает env/project/user плагины, остаются встроенные.
- Документация: `doc/kilo-code-logs.md` §11, `doc/plan/20-examples.md` §8, `doc/state/05-plugin-engine.md`, `doc/plan/21-plugin-implementation.md` (чек-лист закрыт, E5 заблокирован базой).

## Не выпущено — план 21: плагины только на Python (C3/D2/D3)
- Демонтаж YAML-DSL (C3): удалены `_lineops.py`, `_state.py`, `_manifest.py`, `builtin_snapshot.py`, `scripts/generate_builtin_snapshot.py`, `scripts/verify_manifests.py` и все `*/manifests/*.yml`. Плагины — только Python-классы `multi_cli/plugins/<domain>/<name>/plugin.py` (конституция 6.1, ред. 2.5); общая логика — наследование (`git/_base.py`), синонимы — отдельные классы.
- Подсказки переехали из YAML: `multi_cli/hints.yml` → `multi_cli/hints.json`; `PyYAML` больше не требуется (`dependencies = []`). Override — `MULTI_CLI_HINTS` → `./hints.json` → встроенный.
- `on_empty` — политика 6.34: `{policy: ok|warn|error|original|message, message}` (строка-сообщение осталась легаси-формой). `error` даёт `verdict: failed` и `state=empty_error`, exit не меняется. `git/add` переведён на `{policy: message}`.
- `original` — атрибут класса плагина (6.28): `never|always|on_error|only` или `{policy, min_raw_tokens}` (порог по умолчанию 200 токенов); оригинал публикуется отдельным полем `row["original"]` вне `view`.
- `children` (§2.10.1): первый подходящий ребёнок по `when`, `default` при отсутствии совпадений, глубина ≤ 8, цикл — ошибка; недоступный ребёнок не блокирует следующих.
- `hooks.allowed()` переведён с манифестов на `_pyplugin.match`; ошибка матчинга — fail-open.
- Документация (D3): переписаны `doc/state/05-plugin-engine.md`, `06-plugin-catalog.md`, `11-data-formats.md`, `02-cli-config.md` (добавлены ключи `tail_lines_threshold`, `raw`, `info_messages` — всего 30), README. Новый скрипт `scripts/verify_docs.py` сверяет ключи `DEFAULT_CONFIG` с документацией, отсутствие YAML в пакете и ссылки на удалённые модули; тест `tests/test_verify_docs.py`.
- Покрытие `multi_cli` — 100% (`--cov-fail-under=100`), golden byte-for-byte (52 кейса) без изменений.

## Не выпущено — подсказки при успешном прогоне
- Исправлено: подсказки больше не теряются на успешных строках. Дефолты проекции `row.row_hint_only_on_failure` → `false` и `row.success_hint` → `true` (`multi_cli/rowview.py`, `multi_cli/config.py`); раньше при `status=ok` из вывода вырезались и `row.hint` плагина, и `_meta.hint` обёртки, поэтому агент видел только пути к spill-файлам. Флаги сохранены и работают в обе стороны (`row_hint_only_on_failure: true` снова прячет `row.hint` на успехе; `success_hint: false` прячет `_meta.hint`).
- Подсказка плагина публикуется на всех путях обработки, а не только в конце конвейера: `_engine.process()` обёрнут в `_attach_manifest_hint()` (идемпотентно, флаг `_mc_hint_attached`; служебные `_mc_processed`/`_mc_hint_attached` добавлены в `row.drop`).
- Новый ключ манифеста `hint_ok` — подсказка только для зелёного прогона (`status=ok`, `exit=0`, без таймаута и без critical-строк в errors-sidecar, чтобы пайп вида `pytest … | tail` с `exit=0` не объявлялся чистым). При наличии `hint_ok` на успехе публикуется он, на провале — обычный `hint`. Добавлен в `test/{pytest,jest,go-test,cargo-test}` и `lint/{ruff,mypy,eslint,tsc,prettier,clippy}`; `multi_cli/builtin_data.json` перегенерирован.
- `_meta.hint` на успехе больше не зовёт читать файлы: `exec.hint_success` в `multi_cli/hints.yml` прямо говорит не читать `stdout/stderr/view` без указания подсказки строки; подсказка `info.view_file` («как смотреть файлы») добавляется только при провалах.
- Обновлены `README.md`, `start.mdc`, `doc/state/02-cli-config.md`; тесты: `tests/test_rowview.py`, `tests/test_raw_info_options.py`, `tests/test_exec.py`, `tests/test_plugins.py`, `tests/test_lifecycle_plugins.py`. Покрытие `multi_cli` — 100%.

## Не выпущено — порог строк для хвоста при успехе
- Новый ключ `tail_lines_threshold` (int ≥0, дефолт `3`): при `status=ok` хвост из `tail_lines_ok` строк публикуется только если в канале строк больше порога; короткий вывод хвост не получает. Порог применяется к `stdout` и `stderr` (stderr при успехе раньше хвоста не имел).
- Валидация до запуска (rc 2): `tail_lines_threshold` должен быть неотрицательным целым. Покрыто `tests/test_raw_info_options.py` (`TestTailLinesThreshold`); обновлены `README.md` и `start.mdc`.

## Не выпущено — опции конфига `raw.plugins` и `info_messages`
- `raw.plugins` (bool, дефолт `false`): при `true` `--raw` перестаёт отключать пост-обработку плагинов — работают view, critical/success-строки и errors-sidecar, при этом команда по-прежнему исполняется дословно (без rewrite) и дедуп не индексирует вывод. Дефолтное поведение `--raw` не изменилось.
- `info_messages` (bool, дефолт `false`): при `true` всегда публикуются `_meta.hint` и `row.hint` (в том числе при `status=ok`), а успешные прогоны не прячут диагностику — sidecar собирает critical-строки как при ошибке.
- Валидация до запуска (rc 2): `raw` должен быть объектом с булевым `plugins`, `info_messages` — булевым. Покрыто `tests/test_raw_info_options.py`; обновлены `README.md` и `start.mdc`.

## Не выпущено — журнал ошибок по дням и локи без накопления
- `cli-results/errors.log` переехал в датированный каталог: `cli-results/YYYY-MM-DD/errors.log`. Журнал больше не «переживает cleanup» — он удаляется вместе с каталогом дня по `keep_days`; `MULTI_CLI_ERROR_LOG` по-прежнему задаёт явный путь без ротации. Приватность не изменилась (0600, без следования symlink, отказ от hardlink/FIFO, ограниченный flock).
- Лок-файлы id больше не копятся: `release_id_lock` удаляет `<root>/.locks/<sha256(id)>.lock` под удерживаемым flock, `acquire_id_lock` сверяет inode после `flock` и повторяет захват, если файл успели удалить (иначе `OSError(EAGAIN, "cannot stabilize id lock")`), а `cleanup` подчищает свободные локи (занятые пропускает, symlink не трогает). Расположение локов в корне сохранено — запуск через полночь по-прежнему не гоняется с другим процессом.
- Обновлены `README.md`, `start.mdc`, `batch-calls.mdc`, `doc/state/02-cli-config.md`, `doc/state/07-storage-dedup-metrics.md`, `doc/constitution.md` и тесты путей (`tests/test_errlog.py`, `tests/test_security_regressions.py`, `tests/test_plugins.py`, `tests/test_hooks_bench.py`); поведение локов покрыто в `tests/test_store.py` и `tests/test_store_locks.py`.

## Не выпущено — условное выполнение и критерии успеха в multi-exec
- Новые флаги `multi-exec`: `--require "ID=DEP[,DEP]"` (позиция выполняется только если все `DEP` имеют `status=ok`, иначе не запускается: `status=skipped`, `exit=null`, `skipped_by`, `skipped_reason=requirement`, `processing.state=skipped_requirement`), `--stop-on-error` (fail-fast: остальные позиции после первой не-`ok` получают `skipped_reason=stop_on_error`), `--expect "ID=text"` и `--expect-re "ID=regex"` (проверка по выводу: для команды `stdout`+`stderr`, для чтения `read`, при дедупе — снапшот; проверяется только при `status=ok`; провал → `status=error`, `expect_failed=[{kind,expr}]`, подсказка в `hint`, `exit` не меняется). Те же правила доступны в `--input` через ключи элемента `require` (str или list), `expect`, `expect_re`.
- По умолчанию поведение не изменилось: пачка по-прежнему выполняет все позиции независимо от результата предыдущих; `skipped` считается не-`ok` (rc 1, `_meta.skipped`).
- Валидация до запуска любой позиции (rc 2): неизвестный id, зависимость от самого себя, зависимость от более поздней позиции, пустое значение, некомпилируемый regex. `--require` и `--stop-on-error` несовместимы с `--mode parallel` (нужен порядок выполнения).
- Обновлены `README.md`, `start.mdc`, `doc/state/11-data-formats.md`, `multi_cli/hints.yml` и встроенный снапшот `multi_cli/builtin_data.json`; покрытие `multi_cli/exec.py` — 100% (тесты `TestGateHelpers`, `TestRowText`, `TestApplyExpect`, `TestGatesMain` в `tests/test_exec.py`).

## Не выпущено — исправления по результатам аудита
- Несовместимое изменение вывода: контракт «signal-only» (compact v3, `multi_cli/rowview.py`, ключ конфига `row`, `row.schema=3`). Публикуется только то, что отличается от нуля/дефолта и меняет действие модели. Скрыты: `sha256` каналов и view, `view.based_on/plugin/format/applied`, `content_hash`, `_explicit_view`, `processing.{plugin,applied,ratio,defaults_used}`, состояния `applied`/`skipped_not_smaller`, эхо запроса (`filter_expr`, `attrs`, `filter.expr`, `file`, `offset`, `limit`, `symbols.offset/limit`), `_meta.plugins`, `ms`, пустые каналы, int-счётчики `lines`, `bytes` рядом с `text`, `timeout: false`, `exit: 0` при `status: ok`, совпадающий `cmd_executed`, `errors` при `count: 0`, `hint` на успешных строках (кроме дублей) и в `_meta` при успехе, нулевые `_meta.failed/timeout/raw_tokens`, `truncated: false`, пустой `processing`, пустые `*_text`/`preview`. У дубля остаётся только `dup_of` (+range-`lines`). Пути относительные от CWD; каналы ≤ `row.inline_max_bytes` (200 B) — `{"text"}` (guard: NUL, не-UTF-8, секреты, `skipped_protected`, `source_error`; не применяется при `--detail != meta`). Замер `scripts/audit_context.py` на 10 типовых командах: 8007 B (полный) → 1722 B (compact), −78%; отношение к сырому выводу 1.44× → 0.32×.
- Ключи `row`, `_row`, `_detail` исключены из контекста дедупа (`exec._DEDUP_CFG_EXCLUDE`): смена проекции больше не инвалидирует найденные дубли.
- Честные метрики контекста: `_metrics.jsonl` получает emit-записи `kind=emit|batch` с `tokens_baseline` (сырые каналы), `tokens_emitted` (опубликованный JSON, в батче — включая `_meta`) и `net_saved` (может быть отрицательным); `--gain` дополняется теми же полями. `tokens_saved` в записях движка остаётся метрикой «view против raw».
- `emit_jsonl`/`emit_budget_jsonl` получили `keep_defaults`; post-хук в compact не публикует `plugin`/`applied`. Время выполнения возвращено как сигнал: `ms` строки и `_meta.ms` публикуются при `≥ row.ms_threshold_ms` (дефолт 500 мс, `0` — всегда); ключ `show_ms` удалён. Строка `_meta` — терминатор батча и публикуется всегда. Внутренний row, spill, дедуп, `--expand`, treegroup-индекс и integrity-сверки не изменены. Полный формат — `--row full`, `MULTI_CLI_ROW=full` или `row.compact=false`; `keep` возвращает только путевые дропы, структурные правила отключаются своими флагами. Добавлен `scripts/audit_context.py`.
- Новый механизм `treegroup` (`multi_cli/plugins/_treegroup.py`): иерархическая группировка длинных выводов в дерево со счётчиками по уровням-regex (манифест `treegroup.levels` или `--attr treegroup.N`). `view.format="tree"`, индекс узлов `<id>.groups` (байтовые диапазоны проверенного источника) и раскрытие `--expand ID --group N`. Отключается при фильтре, `protected`, `lossless`, JSON, `preserve_list_rows`, lockfile-сводке, NUL, `--raw`, дублях, read-строках, маркерах агентов и отсутствии хеша источника; критические строки всегда попадают в sidecar. Ключ конфига `treegroup`; `multi-search --results` включает `*.groups`; сводка post-хука публикует `groups`.
- Search-плагины больше не теряют critical-строки молча: для `search/*` errors-sidecar пишется из всех critical-строк оригинала, даже при успешном прогоне, а `missing_critical_with_sidecar` кредитует любую строку, присутствующую в sidecar с точным кодированием `×N`. Секция `SUMMARY` в counts-first view не добавляется (совпадения — не ошибки), вместо неё в `hint` указывается путь к sidecar. Ratchet-инвентарь: `search/grep` `missing critical=0`, gate PASS, проходных sample 32 (было 31). Закрыт BUG-RATCHET-search-critical.
- Матрица совместимости с GNU grep: безномерные пустые строки, которые GNU grep 3.12 печатает для regex `-w -x -o`, больше не считаются ожидаемыми записями эталона; оба backend дают PASS 64/64. Расхождение BUG-GREP-wxo закрыто как принятое (артефакт GNU grep, не потеря совпадений).
- Группировка grep/rg требует явные файлы и совпадение labels с путями-аргументами; рекурсивные каталоги больше не группируются, чтобы имена с LF не создавали ложные группы.
- Строгий фильтр команд для встроенных плагинов выбирает исходные текстовые строки до lossy-стадий и сохраняет их порядок, повторы и длину; safe-list по-прежнему может удалить маркеры, а `matched` учитывает результат. Внешние манифесты с `redacts_secrets` сохраняют прежний конвейер; их флаг не гарантирует защиту.
- Встроенный `gh pr` для всех подкоманд без фильтра сохраняет текстовые строки и не применяет preview; JSON остаётся полным.
- CLI поиска отклоняет поток rg без единственного финального события summary или при несовпадении числа match с `matched_lines`, даже если предыдущие JSON-события были корректны.
- CLI fallback поиска проверяет формат потока grep, в том числе повторного прохода `-o`, и отклоняет повреждённые записи до публикации результатов.
- `multi-search --count` отклоняет некорректные или оборванные записи перечисления файлов обоих backend, не выдавая частичную сводку.
- Матрица строгого фильтра проверяет 50 встроенных вызываемых плагинов для трёх источников фильтра, успеха/ошибки и принудительного fail-open.
- Для grep/rg ограничена группировка до явных filename + line-number и простых, однозначных форм; при остальных форматах view не добавляет заголовки групп. Это по-прежнему эвристика, а не полный парсер.
- Несовместимое изменение: `--expand` теперь по умолчанию пишет точные байты spill; для прежнего replacement-декодирования используйте `--text`, `--bytes` остаётся явным синонимом default.
- Оба benchmark отклоняют результат с source_error, включая базовый A/B запуск, даже если spill позднее снова доступен.
- Добавлена матрица sidecar для всех 22 встроенных test/lint/build/pkg плагинов и CLI dedup; raw bypass и ошибки I/O остаются исключениями.
- Engine проверяет SHA-256 доступных cmd/read spill до обработки и сообщает source_error при подмене/удалении; preview/full не показывают непроверенный источник.
- Parallel allowlist требует буквальный каталог `.doc` для jsondoc и не принимает похожие пути; он по-прежнему не является песочницей.
- Search CLI отклоняет невалидный UTF-8 в потоках процесса rg вместо незаметной замены; данные совпадений в base64 обрабатываются отдельно.
- Search CLI отклоняет повреждённые JSON-события rg, включая невалидные поля совпадений и submatches, вместо частичной выдачи или необработанного исключения.
- `--count` без дат также отказывает при обнаруженном исчезновении найденного файла между поиском и перечислением; это не snapshot файловой системы.
- Search валидирует `max_output` и `max_files_per_dir` до запуска backend, отклоняя некорректные лимиты структурированной ошибкой.
- Tree search выбирает файлы внутри каталога по лучшему BM25 score строки, а при отсутствии score — по числу совпадений; полные и overflow результаты остаются доступны.
- Rewrite не дописывает inject/defaults после отдельного `--`; предупреждение отражается в processing, env-префиксы сохраняются.
- Strict tree не показывает частичную карту при переполнении лимита файлов на каталог и сохраняет полный файл совпадений.
- Search учитывает общий бюджет JSONL в `shown` и flat `skipped/files`; strict flat не показывает частичный результат из-за бюджета и сохраняет полный matches_file. Для count/files-only strict при отсечении сохраняет полную сводку в results_file; без strict полный список не сохраняется.
- Search `--flat` с фильтром пропускает строки, потерявшие слово фильтра при усечении исходного текста, сообщает `filter_truncated` и сохраняет полные совпадения в файле; пустой inline при наличии совпадений больше не возвращает rc=2.
- Search `--filter` с `-o` отдельно сообщает счётчики исходных строк и выходных фрагментов и сохраняет метаданные при пустом результате.
- `--count` с датами отказывает при обнаруженном изменении UTC-даты найденного файла между поиском и перечислением или отсутствии его в перечислении; это не snapshot ФС.
- Search с фильтром дат возвращает структурированную ошибку при недоступном или непредставимом mtime, включая перечисление `--count`; ФС не snapshot.
- Cleanup пропускает датированные symlink и не засчитывает неудачное или частичное удаление как успешно удалённый каталог; обработка остальных каталогов продолжается.
- Фиксированный offline benchmark получил opt-in диагностику различий stdout pytest: отчёт сохраняет только категорию, а строгий byte-parity остаётся без изменений.
- `truncate_bytes` не добавляет символ замены при разрезании UTF-8, а сохраняет только полный префикс; маркер добавляется сверх byte-лимита префикса.
- Несовпавшие строки `group_by` получают отдельный заголовок `other (N unmatched)` и не смешиваются с настоящей группой `other`. `regex_extract` использует полное совпадение при неучаствующей первой capture-группе.
- Offline-аудит `npx jest` учитывает наличие локального Jest и отмечает его отсутствие как SKIP, не как FAIL продукта.
- Во всех line-ops терминальный LF отделяется до обработки; dedup и aggregate не учитывают фиктивную строку, реальные пустые строки сохраняются.
- Head/tail line-ops больше не принимают завершающий LF за хвостовую строку, в том числе вместе с dedup и group.
- Generic preview не считает завершающий LF отдельной строкой и сохраняет заявленное число хвостовых строк; это действует также для read view.
- Ratchet inventory отдельно показывает число заданных и отсутствующих фактов и результат гейта каждого sample, не меняя критерии приёмки.
- Grep/rg view консервативно пропускает группировку для некоторых одиночных вводов, shell-конструкций и режимов count/files-only/context/heading, а также `--no-filename`/`-h` и строк с числовым префиксом; другие неоднозначные форматы остаются ограничением.
- `group_by` не создаёт фиктивную пустую строку или группу из завершающего LF; настоящие пустые строки учитываются.
- В read view известные маркеры агентов нейтрализуются без удаления строки; строгий фильтр повторно применяется после замены. Исходный read spill и политика секретов не меняются.
- Fallback при простом basename `--include` отфильтровывает результаты из скрытых каталогов, которые не совпали с include; сложные glob-синтаксисы и обход до фильтра остаются ограничениями.
- Прямой A/B API проверяет порог `large_tokens` до запуска команд и отвергает отрицательные и нецелые значения.
- CLI `tests.fact_recall` учитывает соседний `.errors` или явно указанный sidecar, принимает stderr и статус успеха и возвращает ошибку для недоступного явно заданного файла.
- Ratchet и тесты fact-recall проверяют критические строки sidecar целиком, включая точный счётчик повторений и коллизии представления `×N`, вместо поиска произвольной подстроки.
- Benchmark отклоняет факты из одних пробельных символов до запуска всего пакета; значащие факты с пробелами сравниваются без изменения.
- Явные форматы/branch-флаги и pathspec `git status` больше не группируются как porcelain v1: порядок и разделы view сохраняются, если не задан фильтр. ANSI и известные маркеры агентов могут меняться.
- Lockfile-сводка отклоняет блок, если пути в маркерах `---`/`+++` не совпадают с заголовком: такой блок не маскируется под изменение lockfile.
- `on_empty` больше не выдаёт подтверждение при ошибке, timeout или неполном выводе. `git add` сообщает лишь о завершении без stdout, а не о наличии staged-изменений.
- В простом `git log` дефолтный `-n 10` вставляется перед аргументами, чтобы неявный pathspec не превращал работающую команду в ошибку Git. Для нестандартно записанного исполняемого файла defaults пропускаются.
- Fallback smart-case не выключает регистронезависимость строчного шаблона при втором шаблоне из цифр или пунктуации; для сложных regex семантика backend-ов по-прежнему может различаться.
- Встроенный `git remote` не обрезает длинные URL в line-ops; preview большого списка по-прежнему может опустить строки.
- Для `multi-search -r -e PATTERN PATH` отсутствующий путь больше не трактуется как ещё один шаблон с поиском по cwd; выдаётся ошибка.
- Dedup/range-ref сообщает ratio сохранённого view к исходным байтам и учитывает последнюю строку без LF в метаданных view.
- `git status` больше не подменяет явно заданный формат `--long`, `--branch`, `-b` и короткие кластеры с `-s`/`-b` дефолтным porcelain; обновлён снимок манифестов.
- Встроенный `git branch` не обрезает длинные имена веток в line-ops; превью большого списка и прочие преобразования всё ещё могут ограничивать представление.
- Позиционные файлы multi-search передаются backend как точные пути вместо basename-glob: соседние поддеревья и glob-символы имени больше не подменяют запрос. Сочетания с `--include/--exclude/--results` отклоняются до запуска backend; для них используйте `--root`.
- Оба режима benchmark заранее проверяют все задачи, отвергают пустую строку в `must_preserve` и показывают `facts_checked`; прямые API используют тот же preflight. Факты больше не могут совпасть на искусственной границе stdout/stderr.
- A/B при несовпадении проверенных stdout/stderr сообщает размеры и первый отличающийся байт без текста вывода; побайтовый parity-гейт не ослаблен.
- Встроенный `git status` не обрезает строки на 300 символах, чтобы длинные имена путей сохранялись во view; снимок YAML пересоздан.
- Command stdout с NUL без фильтра больше не попадает в текстовые line-ops: сохраняется побайтный raw и выдаётся подсказка для `--expand --bytes`; текстовые фильтр/preview не гарантируют бинарную точность.
- `git status -z` и статус с разделителем pathspec `--` не получают дефолтные флаги, меняющие вывод или превращающиеся в имена путей.
- Простые `*`/`?` в `--exclude` теперь исключают совпавшие подкаталоги fallback после обхода, не отсекая безусловно явно заданный root; проверены поиск, `-o` и `-c`.
- В fallback явные файловые `--exclude` больше не переопределяются `--include` для проверенных glob: одинаковый порядок правил используется в поиске, `-o` и `-c`.
- Fallback учитывает системные имена каталогов во всём возвращаемом пути, в том числе при root внутри vendor/build; сравнения проверяют обычный поиск и count. Обход и обработка ошибок доступа до фильтрации сохраняются.
- Без `--include` grep-fallback не возвращает скрытые файлы и каталоги ниже явно заданного root, как в проверенных сценариях rg; явно скрытый root и root с `.`/`..` сохраняются. При таких root fallback может обходить скрытые каталоги до фильтрации; parity glob/ignore не заявляется.
- Date-filter простого `git log` применяет `--since-as-filter` вместо обрезающего обход `--since`; коммиты с подходящей датой за старым предком больше не теряются. Нужен Git с поддержкой этой опции.
- Ограничение inline ошибок учитывает повторяющиеся строки и распознаваемые критические строки после преобразований; для такого вывода min-length не подменяет view полным raw. Sidecar и raw сохраняются, исключения и эвристика описаны в BUG-47.
- `--expand` использует неблокирующую advisory-блокировку ID; legacy dedup-view без собственного hash больше не возвращается, а для legacy body проверяется hash под блокировкой исходного ID. Это не защищает от процессов, игнорирующих блокировки, или повторного использования ID после завершения вызова.
- `multi-exec`: `--since/--until` и date-атрибуты теперь отклоняют до запуска весь batch с неподдерживаемыми командами вместо ложного успеха без фильтра. Поддержка по-прежнему ограничена `--read` и безопасным `git log`; прочие способы фильтрации дат нужно задавать в самой команде (BUG-12 остаётся открытым).
- Date-preflight для git log распознаёт также конфликтующие `--since-as-filter`, `--max-age` и `--min-age`; они могут переопределить ограничение даты.
- Распознанные JSON-скаляры также защищены от построчных операций; фильтрованные и невалидные представления не маркируются как JSON. Компактизация удаляет лишь внешние пробелы, сохраняя числовые литералы, повторные ключи и экранирование. Чрезмерно вложенный ввод может не распознаваться.
- Safe-list повторно проверяет текстовый command view после recovery/summary; при известных маркерах не производится min-length/ratio fallback к raw и при необходимости сохраняется пустой view. Raw, sidecar, stderr preview, JSON passthrough и аварийные пути по-прежнему могут содержать исходный текст; секреты не редактируются.
- Ratio-gate проверяет окончательный view после safe-list, recovery и summary относительно байтов исходного spill, а не промежуточный размер; без view ratio равен 1. Ограничение ошибок и lossless обходят gate и могут увеличить view. Оценка токенов по-прежнему приблизительна.
- Встроенный `gh pr` без явного filter сохраняет все строки и длинные заголовки вместо усечения; опасные маркеры в текстовых строках заменяются, выбранные другие формы также проверены. Экономия контекста для полного списка не гарантируется.
- Для command exec с ошибкой/timeout и непустым stderr hint указывает путь к сохранённой диагностике, включая strict filter и raw; бюджет может исключить row, а `output_incomplete` означает неполный захват. Секреты не редактируются.
- По решению пользователя `gh run list` по умолчанию сохраняет все запуски и длинные строки вместо фильтра failed-only; явный filter сохраняется. Опасные маркеры в текстовых строках заменяются, не удаляя всю строку. Старый ratchet failed-only изменён, экономия на этой фикстуре больше не достигает 20%.
- При fail-open команды sidecar восстанавливается из доступных stdout/stderr с проверкой имеющихся hash; при сбое отражается `sidecar_error`. Post-хук передаёт в summary ошибки sidecar и фильтра; ранние сбои и секреты остаются ограничениями.
- Распознанные полные JSON stdout сохраняются от построчных операций и summary во всех плагинах, включая ошибки; явный filter и JSONL вне гарантии. JSON `gh run list` сохраняется целиком. Это не redaction.
- Внутренний `cfg._filter` действует и при прямом вызове command engine без `filter_expr`; raw остаётся доступным.
- Single-mode benchmark проверяет размер и hash stdout/stderr/view, не засчитывая повреждённые или отсутствующие результаты даже без `must_preserve`; оба режима отказываются оценивать raw как view при `filter_error`. Оценка затрат недоступных байтов может быть занижена.
- Новые view содержат SHA-256 собственных байтов; A/B отдельно проверяет целостность view и raw. Старые row без hash не проходят проверку benchmark; hash не аутентифицирует данные.
- Single-mode benchmark отделяет внутренние уникальные spill ID от пользовательских ID задач, чтобы не перезаписывать предыдущие результаты; внешние процессы и действия самих команд не изолированы.
- Batch сохраняет разобранные read-аргументы до выполнения, чтобы изменение существования пути с пробелами не переключило чтение на другой файл; это не снимок файловой системы.
- Batch CLI проверяет все read-спецификации до запуска: некорректные диапазоны, незакрытые кавычки и лишние аргументы дают rc=2 вместо молчаливых дефолтов.
- Подсказка следующего окна содержит запускаемую команду с id и shell-quoted путём; пустые read и filter больше не считают несуществующую строку.
- Signatures читает тот же снимок и поддерживает страницы символов с точным total; лимит по умолчанию — 100, неявная старая выдача до 5000 изменилась. Исправлены пути с пробелами и Unicode-разделители в окнах read и strict preview.
- Preview показывает stderr также при наличии view (кроме strict filter), а завершающий newline больше не вытесняет единственную строку диагностики при лимите 1. Полный stderr остаётся в spill; redaction не гарантируется.
- Журналы errors/metrics и dedup-index записываются с правами 0600 и без конечных symlink/hardlink/FIFO; advisory flock сериализует записи с ограниченным ожиданием; недоступные или занятые журналы пропускаются, поэтому полнота метрик не гарантируется. Родительские каталоги и содержимое журналов не защищены от внешних процессов/redaction.
- При нулевом или отрицательном лимите preview больше не возвращается полный текст из-за среза `[-0:]`; вместо него выводится маркер пропуска.
- После timeout ожидание pipe ограничено, если отделившийся потомок удерживает дескрипторы; полученные байты сохраняются, `output_incomplete` отмечает неполный захват. Это не завершает произвольно отделившиеся процессы.
- Search декодирует rg base64-содержимое с заменой неверного UTF-8, вместо пустой строки; непредставимые имена, выданные backend, вызывают ошибку. Grep fallback может пропускать файлы с неверной кодировкой как бинарные.
- Каждый поиск создаёт отдельные matches/overflow spill-файлы; запись атомарна с правами 0600 и не следует конечной символьной ссылке. Явный `--output` по-прежнему перезаписывает заданный путь.
- Fail-open cmd/read пытается создать strict view из raw stdout/read и явно сообщает об ошибке создания; фильтр не скрывает raw и не является redaction. Для команд с фильтрами/атрибутами отключён dedup, чтобы сохранить metadata. Неверные типы конфигурации plugins/filter отклоняются до запуска multi-exec.
- `--strict-limits` в flat-режиме не публикует частичные строки совпадений или контекста: при их обрезке выдаётся ссылка на полный `matches_file`.
- `--lossless` больше не режет середину явно выбранного длинного read-окна. `--gain` и aggregate теперь учитывают read, а `processing.ratio` при наличии view измеряет итоговый размер после recovery/summary. Это оценка содержимого, не точная стоимость контекста.
- Lockfile summary проверяет обычные unified hunks и их счётчики; не применяется к неполным блокам, rename/copy/mode/binary и C-escaped путям. Инвентаризация содержит sample и golden для всех 50 конкретных манифестов, но только 32 имеют sample с ≥20% экономии и проверенными фактами; это не полная приёмка.
- Убрано предварительное усечение rg: итоги и `matches_file` в flat/tree включают все найденные совпадения после фильтров, а лимиты действуют на inline; широкий поиск может потребовать больше памяти. Исправлен пропуск отдельных результатов fallback `-i -w -x -o` при лишних пустых строках GNU grep; его пустые строки по-прежнему не представляются в JSON.
- Распознаются `FAILED`, `FATAL` и `panicked at` в ошибках. Ratchet теперь использует указанный exit и проверяет факты во view/sidecar, а не по всему row; добавлены тестовые и build/pkg-примеры, но все плагины и пороги не закрыты.
- Spill публикуется атомарно с правами 0600, без перехода по существующей символьной ссылке на самом файле; это не песочница для внешних процессов. Повреждённый dedup-index не останавливает обработку.
- В `git diff` распознанные блоки lockfile заменяются сводкой; соседние блоки не проходят обычные noise/line-op/preview стадии. Safe-list и обработка ошибок всё ещё могут изменить view; полный raw сохраняется. Добавлена fixture с mixed diff, но полный ratchet всех плагинов не закрыт.
- Ужесточён strict filter при chain, preview, min_input_length и ratio-gate; chain не выполняется для lossless/protected. При ограниченном batch stdout теперь сохраняются полные строки head/tail или компактный detail с маркером; standalone expand/symbols не ограничены.
- Добавлены search strict filter/UTC mtime и `--strict-limits`; `-c` включает нулевые результаты в проверенных случаях. Для простого git log и read добавлен фильтр дат с проверкой unsafe/conflicting git-команд до запуска.
- Встроенные YAML и hints снабжены SHA-проверяемым JSON snapshot для запуска без PyYAML; custom YAML по-прежнему требует PyYAML. Повторно собранный wheel содержит snapshot и 51 YAML-манифест (включая родительский); запуск из распакованного wheel с `python3 -S` проверен на `git --version`.
- `multi-bench --ab --runs N` запускает команды по два раза на каждую пробу; тестирует факты, parity и 60% savings на больших выводах. Это не sandbox, и недетерминированный вывод может провалить строгую byte-parity. Отчёт на 13 локальных fixture-задачах — `benchmark/15-benchmark-report.md`.
- Для cargo build/clippy из stderr во view исключаются известные compile-progress строки с сохранением диагностик и полного raw. Для небольшого stderr при неуспешном generic без stdout сохраняется диагностический контекст во view; поддержка иных сценариев остаётся частичной.
- Исправлены различение exit 124/настоящего timeout и сбор контекста в grep fallback. Таймаут завершает группу процессов SIGKILL, но не является песочницей для отсоединившихся процессов.
- Добавлены CLI-флаги `--lossless` и `--until` для поддерживаемых путей. Системные исключения каталогов rg теперь работают и для абсолютных корней.
- Dedup `.ref` v2 хранит content-addressed снимки raw/view с проверкой целостности при раскрытии; это не защита от внешнего удаления или изменения `.objects`, legacy-ссылок и повторного использования ID дубля.
- `-o` возвращает все непустые совпадения, включая Rust Unicode; отрицательные числовые лимиты search отклоняются. Полная grep parity не заявляется. Явные `-e`/`--regexp` работают с позиционным файлом.
- Binary read сохраняет точные байты отдельно и отдаёт метаданные; read поддерживает strict filter и detail full. Symbols сообщает total/shown/truncated и распознаёт модификаторы доступа.
- Объявлены Python ≥3.10 и PyYAML ≥6, добавлен console script `multi-bench`. JSON-объекты и массивы без явного filter защищены от построчных преобразований. `gh run view` отделён от list-фильтра.
- Sequential batch сохраняет исходный порядок опций и позицию последнего `--input`. Поиск исключает настроенный spill вне `--results`; fallback исключает ряд vendor/build каталогов.
- Для обработанных error-плагинов без распознанных диагностик создаётся пустой sidecar, включая dedup; raw bypass не проходит обработку. Для распознанных повторов сохраняется кратность. Benchmark считает стоимость из view и при отсутствии успехов возвращает null; A/B не доказывает общую parity.
- Для команд и read с одним ID введена межпроцессная advisory flock-блокировка до очистки или исполнения; неудачный read больше не удаляет ранее сохранённый результат. Успешное повторное использование ID и внешние процессы всё ещё могут перезаписать файлы.
- Большой неуспешный текстовый вывод: sidecar содержит распознанные критические строки с кратностью идентичных строк, сводка ограничена; для cargo build/clippy в проверенных сценариях сохранён контекст stderr. Ограничение inline и поддержка диагностики остаются частичными.
- Восстановлены семь build-манифестов в `plugins/build_ops`: прежний каталог `build` был исключён из snapshot. Восстановление по тестам и плану не является побайтной копией прежних файлов; wheel содержит манифесты.
- Post-хук обрабатывает готовый `tool_response` и не исполняет команду повторно; parallel отклоняет shell-операторы и известные опасные флаги, но не является песочницей.
- Spill stdout/stderr сохраняется побайтно; hash-имена устраняют коллизии разных id; dedup учитывает настройки и проверяет содержимое источника. Не переиспользуйте id.
- `--expand` раскрывает stdout/read побайтно (включая бинарный read), `--text` включает replacement-декодирование, `--view` показывает view; JSON-компактизация не удаляет поля и массивы. Окна read сохраняют окончания строк, работают пути с пробелами; raw-read отключает post-processing.
- Исправлены git log `-1`, опасная инъекция `git diff -U0`, метрики без view и проверка входов/фактов benchmark.
- Строгий фильтр больше не возвращает в view строки recovery/summary, не проходящие фильтр; ошибки остаются в sidecar. Preview показывает имеющийся view вместо сырого вывода. Общий лимит ошибок без фильтра всё ещё не выполнен.
- Search: исправлены обработка `--`, `-v`, полный подсчёт `-c`, диагностика backend и ошибки записи, контекст соседних совпадений rg и разбор двоеточий в GNU grep fallback. Совместимость с grep остаётся частичной.
- Релиз не готов; открытые проблемы и частичные исправления перечислены в `doc/bugreports/README.md`.

## Проверка CLI (2026-12-06)
- Добавлены частичные grep-алиасы и subprocess-справочник с отчётом; совместимость с GNU grep неполная.
- Pre-rewrite пропускает shell-операторы и подстановки, чтобы не менять смысл составных команд.
- Отмечены блокеры: grep-расхождения и отсутствие маскирования секретов; повторное выполнение post-хуком исправлено позже.

## C6–C7 (2026-12-06)
- **dedup**: sha256-индекс дня, stdout-дубли и read-срезы (`range_refs`), TTL 0.5ч, raw и секреты, обнаруженные ограниченными эвристиками, не индексируются.
- **`multi-search --results`** — поиск по spill-файлам прошлых прогонов.
- **`--symbols FILE`** / **`--read "FILE signatures"`** — regex-оглавление символов.
- **`max_output_tokens`** — batch JSONL ограничен по байтам с маркером и head/tail; standalone expand/symbols и ошибки аргументов не ограничены.
- **Хуки Claude Code**: `hooks/claude-{pre,post}.sh`, opt-in `MULTI_CLI_HOOKS=1`, allowlist по манифестам, fail-open, exit 0.
- **multi-bench**: tasks.json + `must_preserve` + `cost_per_success` (+ baseline `delta_pct`).
- H13: `--help` → exit 0 (exec и search).

## C5 (2026-12-05)
- Плагины build/pkg/gh/docker (16 манифестов), `defaults.args` + `skip_if_present`, `flag=value` в `_has_flag`.

## C4 (2026-12-05)
- Тестовые и линтерные плагины (12 манифестов): pytest/jest/go/cargo, ruff/eslint/tsc/mypy/clippy/prettier.
- `sm_fired`-контракт: сработавший state_machine заменяет base line_ops.

## C3 (2026-12-05)
- Плагин `read` (окно с omitted-метками), 10 search-манифестов, caps из манифеста в pcfg.

## C2 (2026-12-04)
- Плагины git (12 манифестов), manifest-caps, extends, skip_if_present.

## C1 (2026-12-03)
- Ядро: store/errlog/metrics, engine (gate/fail-open/редакции), exec-флаги --detail/--expand/--raw/--gain/--filter/--since/--attr.

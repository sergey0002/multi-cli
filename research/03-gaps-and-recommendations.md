# 03. Недоработки multi-cli и рекомендации по внедрению лучших технологий

Оценка по состоянию ветки `arena/b4fc7ef6-multi-cli` (база `d4c0c0b`), сверенная с кодом `multi_cli/*.py` и живыми прогонами в песочнице. Источники конкурентов — в [02-competitors/](02-competitors/README.md), статистика — в [01](01-commands-statistics.md).

## 0. Что уже соответствует лучшим практикам (не ломать)

| Практика | Источник практики | У нас |
|----------|-------------------|-------|
| Spill полного вывода + путь в инлайн | Claude Code/Gemini/OpenCode spill-модель | ✅ всегда, + `bytes/lines/sha256` |
| Лимиты поиска + дерево-карта + overflow | SWE-agent cap, ACI tree | ✅ `--max-per-file/--max-total`, `max_files_per_dir` |
| BM25-реранк как lite evidence extraction | Squeez/context-mode | ✅ `--rank bm25` + `matches_file` |
| Батч N команд одним вызовом | Anthropic programmatic tool calling; 10.8 tool calls/запрос (TraceLab) | ✅ `--cmd/--read` многократно |
| Ошибки-как-промпты | Anthropic «error responses are prompts» | ✅ `hints.yml` + `hint` в каждом ответе |
| Журнал ошибок для доработки хелперов | итеративный tool design | ✅ `errlog` (usage_error/timeout/…) |
| Хвост stderr при ошибке, exit codes 0/1/2 | head+tail семантика | ✅ `tail_lines_error`, маркер `...[cut]` |
| Statelessness, детерминизм, zero-deps | Snip/Token-Saver философия | ✅ |
| Отказ сканировать repo root без `--include` | защита от взрыва вывода | ✅ |
| 100% тестовое покрытие | — | ✅ (но см. Н6: покрытие кода ≠ качество вывода) |

---

## 1. Недоработки (детально)

### Н1. Нет content-aware процессоров по типам команд ⭐ критично

**Симптом:** `multi-exec` одинаково относится к `git status` (40 строк шума), `pytest` (тысячи строк) и `echo` — единственная обработка: `tail_lines_*` + `truncate_line`. Сырой stdout целиком уезжает в spill, инлайн для `ok` — **ноль строк** по умолчанию: агент не видит ничего, пока не сделает лишний `read`-вызов.

**Источник истины:** 36 процессоров Token-Saver (pytest −95%, npm install −99.9%, git diff --stat −96%), 100+ YAML-фильтров Snip, пер-командные форматтеры rtk/sqz/lean-ctx ([token-saver](02-competitors/token-saver.md), [rtk](02-competitors/rtk.md)). Внутри shell-вызовов (33–45% всех tool calls) доминируют git/файлы/тесты — именно они требуют процессоров ([01](01-commands-statistics.md)).

**Влияние:** главный упущенный источник экономии; без него наш «спил-модель» экономит инлайн, но агент платит read-вызовами и не получает агрегатов («2 failed / 279 passed»).

**Усилие:** среднее (модуль `processors/`, реестр по префиксу команды).

### Н2. Нет strip ANSI / шума / прогресса

**Симптом:** ANSI-escape, спиннеры, `ExperimentalWarning`, списки маршрутов, прогресс `curl`/`npm` не фильтруются вообще (grep по коду: `ansi|escape|color` в `multi_cli/` — отсутствует).

**Источник:** ANSI = **25% байт** громкого лога; суммарно strip ANSI + warnings + списки = **−97.5%** при сохранении всех действуемых строк ([balazscsorba](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)); rtk начинает именно со strip ANSI; curl-прогресс 2122 → 0 токенов (Token-Saver).

**Влияние:** бесплатная экономия без риска потери фактов; плюс читаемость.

**Усилие:** низкое (регэкспы + набор «шумных» паттернов, выключаемых конфигом).

### Н3. Нет inline-превью (head+tail) для успешных команд

**Симптом:** при `tail_lines_ok: 0` (дефолт) агент получает только `{path, bytes, lines, sha256}` — чтобы увидеть «2 failed», он обязан читать spill. Для ошибок — только хвост (`tail`), без head: начало traceback/лога теряется.

**Источник:** Claude Code даёт превью 2K даже со spill; trimhook — head 60% / tail 40% + путь в маркере; Codex head+tail; SWE-agent — «информативный, но лаконичный фидбек» ([claude-code](02-competitors/claude-code.md), [trimhook](02-competitors/trimhook.md)).

**Влияние:** лишний tool call на каждый «а что там в выводе?»; при N=10.8 вызовов/запрос это заметно (overhead схемы + ассистент-токенов).

**Усилие:** низкое-среднее (поле `preview: {head, tail, omitted_lines}` при превышении порога; сам spill не трогаем).

### Н4. Нет дедупликации повторных выводов

**Симптом:** повторный `git status`, повторное чтение тех же строк, повторный прогон тестов без правок = полный дубль в контексте.

**Источник:** sqz — 13-токеновые референсы, повторный git status −78%, повторное чтение L41-80 −87%, тот же cargo test −89% ([sqz](02-competitors/sqz.md)); context-mode — BM25 по архиву выводов; tokenslim — cache повторов (−21.5% на транскрипте).

**Влияние:** в multi-turn это квадратичный рост (см. Paritok ≈3350·N²). У нас уже есть `sha256` у каждого spill — почти готовая основа для дедупа.

**Усилие:** среднее (индекс sha256 за день в `cli-results/`; ответ вида `"stdout": {"dup_of": "id_prev", "sha256": …}` + экономия на записи).

### Н5. Нет метрик экономии и оценки токенов

**Симптом:** в `_meta` нет ни `tokens_est`, ни `tokens_saved`, ни агрегата «сколько сэкономил батч». Невозможно ответить на вопрос «работает ли инструмент».

**Источник:** `rtk gain` (метрика на каждый прогон), Token-Saver `token-saver benchmark` + `audit_compression.py`, headroom `tokens_saved/compression_ratio` ([rtk](02-competitors/rtk.md)).

**Влияние:** без baseline любая оптимизация — плацебо; обещать «−X%» нельзя.

**Усилие:** низкое (bytes/4 эвристика + таблица raw-vs-compressed на бейзлайнах).

### Н6. Тесты покрывают код, но не качество вывода

**Симптом:** 240 тестов / 100% coverage проверяют *поведение*, но нет фиксированных бейзлайнов «вот сырой вывод pytest → вот ожидаемый инлайн»; регрессия сжатия не отловится.

**Источник:** рatchet-подход Token-Saver (`tests/compression_baselines.json`, CI падает при ухудшении), fact-recall тесты tokenslim ([token-saver](02-competitors/token-saver.md), [tokenslim](02-competitors/tokenslim.md)).

**Усилие:** низкое (набор fixture-выводов + golden JSON).

### Н7. Нет интеграции с харнессами (работаем только по явному вызову)

**Симптом:** агент в Claude Code/Codex/OpenCode не знает про `multi-exec`, пока ему не напишут в промпте; обычные `git status` идут мимо нас.

**Источник:** rtk (`rtk init -g` — PreToolUse hook, 18 клиентов), sqz/trimhook/Token-Saver (хуки), context-mode/lean-ctx (MCP) ([rtk](02-competitors/rtk.md)).

**Влияние:** охват = 0 «самостоятельных» команд агента; наша экономия только там, где агент сознательно батчит.

**Усилие:** среднее (PostToolUse/PreToolUse-скрипт-перехватчик + документация установки; опционально MCP-обёртка).

### Н8. Лимиты в строках/байтах, не в токенах

**Симптом:** `tail_lines`, `truncate_line`, `max_output` — строки/байты; 256 строк могут быть 1K или 10K токенов (аргумент issue Codex #6426).

**Источник:** Codex переходит на токен-лимиты; Claude Code — символы с явным пересчётом; Paritok считает всё в токенах ([codex-cli](02-competitors/codex-cli.md)).

**Усилие:** низкое (`tokens ≈ bytes/4` в `_meta`, позже — опциональный tiktoken).

### Н9. Обрезка лимитов поиска — молчаливая, не «отказ с руководством»

**Симптом:** `--max-total`/`--max-per-file` обрезают список (`skipped` в flat-режиме), но паттерн SWE-agent — **не выдавать усечённый список, а требовать уточнения** — реализован не полностью (в tree-режиме есть `hint_tree_overflow`, но нет жёсткого «N>лимита → сузьте запрос» как первичного ответа).

**Источник:** SWE-agent: cap 50, при превышении — отказ + подсказка сузить; это дало +2.3 п.п. к resolve против выдачи списка ([swe-agent-aci](02-competitors/swe-agent-aci.md)).

**Усилие:** низкое (hints + режим `--strict-limits`).

### Н10. Нет символьных режимов чтения/поиска

**Симптом:** только `--read +offset limit` (окно) и файловый tree. Нет «карты символов»/сигнатур — фаза «понять код» (19% промптов) остаётся дорогой.

**Источник:** aider repo-map (1–4K токенов вместо 50–500K), Serena/token-savior (−43% сессии), lean-ctx signatures-режим ([aider-repo-map](02-competitors/aider-repo-map.md), [symbol-navigation](02-competitors/symbol-navigation.md), [lean-ctx](02-competitors/lean-ctx.md)).

**Усилие:** среднее для MVP (`--read signatures` через `rg`-паттерны определений; `--symbols` в search); высокое для настоящего tree-sitter.

### Н11. Нет поиска по архиву spill

**Симптом:** `cli-results/**` копится, но найти в прошлых выводах можно только ручным `grep` по файлам; агент вместо «погрепать архив» перезапускает команду.

**Источник:** context-mode (FTS5/BM25 по выводам: повтор = дёшево) ([context-mode](02-competitors/context-mode.md)).

**Усилие:** низкое-среднее (обход `cli-results/**/*.stdout` через существующий `rg`-движок search).

### Н12. Нет протокола `detail: concise|detailed` и «омаргенивания» JSON

**Симптом:** ответ всегда в одной фиксированной форме; JSON-вывод (`--cmd "id=x :: cat a.json"`) не нормализуется (`jq -c`/strip null), превращаясь в 2× дороже pretty-текста.

**Источник:** Anthropic `response_format` enum (concise = ⅓ токенов); sqz JSON-процессор (−17…57%) ([anthropic-context-api](02-competitors/anthropic-context-api.md), [sqz](02-competitors/sqz.md)).

**Усилие:** низкое.

### Н13. Мелочи

- `--help` возвращает exit 2 (спецкод) — ломает `&&`-цепочки в скриптах; стоит 0/отдельный код.
- `parallel`-white-list узкая (`echo` → `parallel denied`) — безопасно, но нужен понятный hint со списком разрешённых префиксов (проверено: hint подставляется, но состав списка неочевиден).
- Нет `--expand id` (получить полный вывод по id одной командой) — приходится лезть в JSON за путём.
- `hints.yml` не содержит рецептов «дешёвых» флагов (`git status --porcelain`, `pytest -q --tb=line`, `gh … --jq`) — агент не обучается экономии через наши подсказки.

---

## 2. Рекомендации по внедрению (дорожная карта)

### P0 — «дёшево и сразу» (1–2 дня работы)

| # | Что | Конкретика | Откуда идея |
|---|-----|------------|-------------|
| P0.1 | **Strip ANSI + шумовые паттерны** | регэксп ANSI, `ExperimentalWarning`, спиннеры/прогресс-строки; выкл. конфигом `strip_noise: true` | rtk, Token-Saver, замер −25…−97% |
| P0.2 | **Token estimate в `_meta`** | `tokens_est = bytes/4` по stdout/stderr/read + суммой по батчу | rtk gain, Paritok |
| P0.3 | **Golden-бейзлайны качества** | `tests/baselines/*.json`: сырой fixture (pytest 2 fails, git status, npm install) → ожидаемый инлайн; CI-рatchet | Token-Saver ratchet |
| P0.4 | **Head+tail превью** | если stdout > N строк: `preview: {head: 10, tail: 10, omitted: K}` + всегда `path`; ошибки — head тоже | trimhook, Claude Code |
| P0.5 | **Hints: рецепты дешёвых команд** | в `hints.yml` добавить «для git → `--porcelain/-sb/-U0/oneline`», «для тестов → `-q --tb=line --lf`», «для JSON → `jq -c`» | [01 Часть B](01-commands-statistics.md) |
| P0.6 | **Exit code `--help` = 0** | отдельный спецкод только для usage-ошибок | UX |

### P1 — ядро ценности (3–7 дней)

| # | Что | Конкретика | Откуда |
|---|-----|------------|--------|
| P1.1 | **Движок процессоров** | `multi_cli/processors/`: реестр `prefix → handler` (`git `, `pytest`, `npm `, `cargo `, `docker `, `ruff`, `eslint`, `ls`, `find`, `tree`, `grep/rg`); цепочка `can_handle → ratio gate → fallback generic`; конфиг — YAML-профили в духе Snip (расширение `multi-cli.json`) | Token-Saver/rak/Snip |
| P1.2 | **Дедуп по sha256** | индекс `cli-results/<day>`: при повторе `"stdout": {"dup_of": …, "ref": true}` вместо полного пути; опция `dedup: true` | sqz, tokenslim cache |
| P1.3 | **Поиск по архиву spill** | `multi-search --results "pat" --root cli-results` (переиспользовать rg-движок + BM25) | context-mode |
| P1.4 | **Отказ-с-руководством при лимитах** | при `skipped>0` в tree/hint: «N совпадений > max_total — сузьте --pattern/--include» (не отдавать молча усечённое) + `--strict-limits` | SWE-agent cap-50 |
| P1.5 | **`--expand ID` / `--detail`** | `--expand` — полный spill по id; `--detail {meta,preview,full}` — протокол concise/detailed | sqz expand, Anthropic enum |
| P1.6 | **Нормализация JSON в выводе** | авто `jq -c`-режим для JSON-спилов (`"json": true` в meta), strip null/пустых | sqz JSON |
| P1.7 | **Хук-интеграция (opt-in)** | `multi-hook.sh` для PreToolUse/PostToolUse Claude Code/Codex/OpenCode: переписывает `git status` → `multi-exec`/процессор; **не трогать** core-тулзы (урок Paritok) | rtk, Token-Saver |

### P2 — стратегически (по оценке, 2–4 недели)

| # | Что | Конкретика | Откуда |
|---|-----|------------|--------|
| P2.1 | **Символические режимы** | `--read signatures` (rg по `^(def|class|func|fn|function)`), `--symbols` в search (group by file), позже tree-sitter | aider map, Serena, lean-ctx |
| P2.2 | **Token-budget как жёсткий потолок** | `max_output` считать в токенах, бинарный поиск обрезки (как aider по map-tokens) | aider, Codex issue #6426 |
| P2.3 | **MCP-обёртка** | tools: `exec_batch`, `read_files`, `search_code` (JSON in/out) — врезка в любой клиент без хуков | sqz-mcp, lean-ctx |
| P2.4 | **Методология замеров A/B** | скрипт `multi-bench`: N репрезентативных задач, с/без, метрики: total tokens, tool calls, reruns, success, **cost per successful task** (не % сжатия!) | computalis-чеклист, arXiv 2607.12161, Paritok |
| P2.5 | **Опциональная LLM-саммаризация** | только для логов > порога, с явным маркером `SUMMARY (not original)`; детерминизм остаётся дефолтом | Gemini distillation, jev-pruner |
| P2.6 | **Safe-список несжимаемого** | stack traces, PEM, миграции, sha256/пути/id — protected-токены (не трогать никогда) | sqz safe mode, LLMLingua protected |

### Порядок работ и ожидаемый эффект

```
P0 (быстро)        → ожидаемо −30…−60% инлайн-шума + честные метрики
P1 (ядро)          → −70…−95% на целевых командах (pytest/npm/git), dedup −78…−89% на повторах
P2 (стратегия)     → reads-слой (−40%+ на понимании кода) + охват без явного вызова
```

**Критерий успеха (единственный значимый):** ⭐ **cost per successful task** при неизменном/выше success rate — не процент сжатия ([computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents), [2607.12161](https://arxiv.org/html/2607.12161)). Честность цифр: обещать «−X% вывода таких-то команд», проверять на бейзлайнах, никогда не обещать «−X% bill».

## 3. Риски внедрения

| Риск | Митигация (из research) |
|------|-------------------------|
| Lossy-сжатие → агент перезапускает команды (JetBrains: +13–15% траектории) | ratio gate (не сжимать, если выигрыш < порога), critical-line recovery, head+tail, spill-путь всегда |
| Потеря строки ошибки в середине | recovery error-строк (Token-Saver), никогда не обрезать traceback-класс (safe list) |
| Слом prompt cache при «умной» очистке | детерминизм; при будущей компактации — чистить пачками (`clear_at_least`) |
| Завышенные заявки (60–90% vs −48% vs 3.7% spend) | публиковать только independent-замеры + классифицировать evidence |
| Регрессия качества сжатия | golden-бейзлайны + CI-ratchet (P0.3) до начала P1 |

## 4. Итоговая таблица «недоработка → решение → источник»

| Недоработка | Решение | Приоритет | Конкурент-источник |
|-------------|---------|-----------|-------------------|
| Н1 нет процессоров | движок `processors/` + YAML-профили | P1.1 | Token-Saver, rtk, Snip, sqz |
| Н2 нет strip ANSI/шума | регэкспы + конфиг | P0.1 | rtk, замеры balazscsorba |
| Н3 нет превью | `preview head+tail` в JSON | P0.4 | trimhook, Claude Code |
| Н4 нет дедуп | sha256-индекс дня → `dup_of` | P1.2 | sqz, context-mode, tokenslim |
| Н5 нет метрик | `tokens_est` + gain-агрегат | P0.2 | rtk gain, headroom |
| Н6 нет quality-тестов | golden baselines + ratchet | P0.3 | Token-Saver, tokenslim |
| Н7 нет hook/MCP | opt-in перехватчик + MCP | P1.7/P2.3 | rtk, sqz-mcp, lean-ctx |
| Н8 лимиты не в токенах | `tokens` в конфиге/мета | P2.2 | Codex #6426, aider |
| Н9 молчаливая обрезка поиска | strict-limits + «сузьте запрос» | P1.4 | SWE-agent |
| Н10 нет символов | `signatures`/`--symbols` | P2.1 | aider, Serena, lean-ctx |
| Н11 нет поиска по spill | `--results` по архиву | P1.3 | context-mode |
| Н12 нет detail-протокола/JSON | `--detail`, `jq -c` авто | P1.5/P1.6 | Anthropic, sqz |
| Н13 мелочи (help exit, expand, hints-рецепты) | правки | P0.6/P0.5 | — |

---

### Источники этого документа

Карточки конкурентов: [02-competitors/](02-competitors/README.md). Ключевые внешние ссылки: [computalis evidence-led comparison](https://www.computalis.cc/p/token-saving-tools-for-coding-agents) · [arXiv 2607.12161 Token Reduction ≠ Cost Reduction](https://arxiv.org/html/2607.12161) · [arXiv 2609.22114 Paritok](https://arxiv.org/pdf/2609.22114) · [Anthropic writing tools](https://www.anthropic.com/engineering/writing-tools-for-agents) · [SWE-agent ACI](https://github.com/SWE-agent/SWE-agent/blob/main/docs/background/aci.md) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20) · [SWE-chat](https://arxiv.org/pdf/2604.20779v2) · [TraceLab](https://tracelab.cs.washington.edu/paper.pdf)

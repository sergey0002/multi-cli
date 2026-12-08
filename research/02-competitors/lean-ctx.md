# lean-ctx — режимы чтения файлов + паттерны сжатия для 95 команд

**Слой:** 1 + 3 (CLI output + reads). **Репо:** [yvgude/lean-ctx](https://github.com/yvgude/lean-ctx). **Лицензия:** Apache 2.0. **Язык:** Rust (binary + MCP server).

## Технологии

- **10 способов прочитать файл** в одной тулзе: от полного текста до **карты структуры** и **только сигнатур** (signatures mode) — «читай структуру, тела — по запросу».
- **Паттерны сжатия для 95 shell-команд** (per-command форматтеры, как у rtk/Token-Saver).
- Кэш: повторное чтение неизменённого файла — **~13 токенов** (референс вместо контента).
- Точка врезки: `lean-ctx wrap claude` (обёртка запуска агента) + MCP.

## Плюсы

- Атакует одновременно reads-слой (сигнатуры вместо тел) и CLI-слой — редкое сочетание.
- Идея «map/signatures/full» — прямое продолжение ACI-окна SWE-agent, доведённое до 3-ступенчатой деградации.
- Кэш повторов — как у sqz.
- Apache 2.0.

## Минусы

- Цифры **только first-party** (авторские, GPT-4o-токенизатор, собственный репо из 50 файлов).
- Обёртка запуска агента (`wrap claude`) — более инвазивная интеграция, чем наша обёртка команд.
- Независимые обзоры отмечают «самый амбициозный, но без нейтральных чисел».

## Доказательства (first-party)

- Проект автора (50 файлов): **533 200 → 8 000 токенов** в map-режиме, **→ 14 000** в signatures-режиме;
- Повторное чтение неизменённого файла из кэша: **~13 токенов** (−97%+ к повторному чтению);
- Независимый head-to-head (ComputingForGeeks, один репозиторий): lean-ctx не входил в топ; топ был token-savior −43%, claude-token-efficient −40%, caveman −38% ([balazscsorba](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)).

## Сравнение с multi-cli

| | lean-ctx | multi-cli |
|---|----------|-----------|
| Чтение | 10 режимов включая signatures/map | `--read +offset limit` (окно) |
| Повторы | кэш-референсы | ❌ |
| Команды | 95 паттернов сжатия | нет процессоров |
| Поиск | — | BM25+дерево+лимиты ✅ |

**Что взять:** режимы `--read {full,window,signatures}` (signatures — через `rg` по `def|class|function` или ctags как MVP), кэш-референсы повторных чтений.

**Источники:** [GitHub lean-ctx](https://github.com/yvgude/lean-ctx) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)

## Кодовый разбор (декабрь 2026, исходники `yvgude/lean-ctx`)

Клон `.rivals-src/lean-ctx` — крупная платформа (read path: MCP+shell hook; wire path: opt-in proxy). Разобран README (Select/Control/Learn/Prove + Shadow Mode).

**Select — 16 read-режимов:** `auto, full, map, signatures, diff, aggressive, entropy, task, reference, lines:N-M, anchored, full-compact, raw, density:X` (+ aliases `cognitive/mdl`→map):
- **`density:0.4`** — «SDE-style budget compression»: оставить **наиболее энтропийные строки**, пока не останется ~40% токенов; **детерминировано**;
- **`signatures` + JIT disclosure** — outline с line-spans, указывающим на `lines:N-M` (контекст сначала, тела по запросу) — точнее нашего `--symbols` MVP;
- eligible **cached re-reads → компактный референс** вместо повторного контента;
- shell: **85+ паттернов** сжатия + **250+ passthrough-правил**; tree-sitter AST для 27 языков (вне zero-deps); CCR-восстановление через `ctx_expand`.

**Control:** PathJail (доступ к ФС в scope), content filters (warn/redact/block), context budgets, host-owned model choice.

**Learn:** session memory (CCP), knowledge graph с validity windows, property graph (imports/calls/exports/type_ref) для ранжирования.

**Prove:** `lean-ctx inspect` (записанные policy-решения), Cockpit (браузер: токены/компрессия/spend), Context Proof (`ctx_proof/ctx_verify` — экспорт audit trail + runtime-проверка политик).

**Shadow Mode** — **симулированный baseline** «сколько стоило бы без нас» из несжатых счётчиков (без второго прогона); честно: оценка, не измерение качества; метрика **CPAO (cost per accepted outcome)**; `lean-ctx savings --period week`, `value-report`, `shadow --latest`.

**Что взяли в plan:** shadow-baseline для `multi-bench` (06.6 — считать baseline из raw-счётчиков, не прогоняя второй раз), `density`-режим как P2-альтернатива head+tail (01), signatures+spans → `--read signatures` (06.4), CPAO = cost_per_success ✓.

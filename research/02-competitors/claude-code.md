# Claude Code — харнесс: лимиты, spill, компактация, context editing

**Слой:** харнесс (truncation + compaction + API context management). **Документация:** [code.claude.com/docs/en/tools-reference](https://code.claude.com/docs/en/tools-reference).

## Технологии обрезки вывода Bash

| Условие | Что получает модель |
|---------|---------------------|
| Успешная команда ≤ ~**30 000 символов** | inline целиком |
| Успешная команда > 30K | **spill-файл** + превью ≤2K символов (в некоторых сессиях head+tail); дальше — Read/grep по файлу |
| Упавшая команда ≤ ~**10 000 символов** | inline |
| Упавшая команда > 10K | head+tail excerpt ~10K из read-back окна, **без пути к файлу** (известная боль) |
| Выход > 5 GB | команда убивается |

- `bashOutputMaxChars` (4K–128K) — потолок inline для успешных; `BASH_MAX_OUTPUT_LENGTH` (≤150K) — read-back окно; MCP-результаты — **25 000 токенов** (предупреждение с 10K), ап to 500K символов через аннотацию `anthropic/maxResultSizeChars`, большие — на диск + ссылка.
- «Бенефициальные» exit 1 (grep/find/diff/git diff) не считаются ошибкой.
- **/compact** — саммаризация истории («архитектурные решения, нерешённые баги, детали имплементации» + 5 недавно читаемых файлов), auto-compact по порогу (`autoCompactWindow`).

## Технологии context management (API)

- **context editing / clear_tool_uses** — серверная вычистка старых tool_result (триггер по умолчанию 100K токенов, keep=3 последних пары, `clear_at_least`, `exclude_tools`); **−84% токенов** на 100-турновом eval, **+29%** качества (с memory tool **+39%**) ([claude.com](https://claude.com/resources/articles/context-management?s=08)).
- **Tool-result clearing** — замена старых результатов плейсхолдером при сохранении tool_use-записи (агент помнит, что вызывал, но не грузит payload).
- **Tool search / defer_loading** — схемы MCP-тулз не грузятся заранее: стартовый контекст 77K → 8.7K; точность MCP-выбора 49%→74% (Opus 4) ([platform docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/manage-tool-context)).
- **Programmatic tool calling** — цепочка вызовов одним код-блоком в sandbox: промежуточные результаты **не входят в историю**.
- **Writing tools for agents** ([anthropic.com](https://www.anthropic.com/engineering/writing-tools-for-agents)): возвращать только high-signal, `response_format: concise|detailed` (concise = ⅓ токенов), pagination/range/filter/truncation дефолтами, ошибки — как промпты («Found 847… уточните диапазон» вместо ERROR 42).

## Плюсы

- Спил-модель + ссылка (та же, что у multi-cli) — подтверждена ведущим харнессом.
- Многослойность: потолки → spill → компактация → server-side clearing.
- Concise/detailed — готовый UX-протокол для наших `_meta.hint`.

## Минусы

- Упавшие команды >10K — head+tail **без пути к файлу** (теряется середина); правки типа trimhook живут именно на этой боли.
- Дефолтные потолки в символах/строках, не в токенах.
- Компактация — lossy; чистка ломает prompt cache (компенсируется `clear_at_least` и редкими батчами).

## Доказательства

- vendor research: −84% токенов / +29…39% качества; официальные числа лимитов (документация + независимые верификации [aiparabellum](https://aiparabellum.com/claude-code-bash-output-truncated/)).

## Сравнение с multi-cli

| | Claude Code Bash | multi-exec |
|---|------------------|------------|
| Спил + путь | ✅ (только >30K, превью 2K) | ✅ **всегда**, + sha256 + bytes/lines |
| Инлайн для малых | весь вывод | только метаданные (+tail по конфигу) |
| Head+tail маркер | для ошибок | ❌ |
| Батч N команд | ❌ (1 команда/tool call) | ✅ |
| Компактация/очистка | ✅ (харнесс) | ❌ (вне scope) |

**Что взять:** дефолтный inline-превью (head+tail с путём), explicit-лимит в **токенах** (не символах), принцип «ошибка как промпт» (у нас уже есть hints — продолжать).

**Источники:** [tools reference](https://code.claude.com/docs/en/tools-reference) · [writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents) · [context management](https://claude.com/resources/articles/context-management?s=08) · [manage tool context](https://platform.claude.com/docs/en/agents-and-tools/tool-use/manage-tool-context) · [issue #114401](https://github.com/anthropics/claude-code/issues/114401)

## Кодовый разбор (декабрь 2026, `anthropics/claude-code`)

Клон `.rivals-src/claude-code`: в репозитории **нет исходников CLI** (CHANGELOG, examples, mods, plugins, scripts — npm-пакет поставляется обфусцированным). Документация хуков/плагинов — единственный публичный источник поведения (PostToolUse/PreToolUse, `updatedToolOutput`, `decision: block`, Spill-каталоги плагинов) — карточка опирается на неё и независимые разборы; **новых кодовых фактов репо не дало**. Интеграционные выводы других карточек (trimhook про permission-матчинг rewrite, token-saver про PostToolUse) — из их кода и остаются релевантными для plan 06.5.

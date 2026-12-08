# OpenCode — централизованная трuncation-политика рантайма

**Слой:** харнесс. **Репо:** [anomalyco/opencode](https://github.com/anomalyco/opencode) / opencode.ai.

## Технологии

- **Один центральный полис в рантайме** — `Truncate.output(...)` (`packages/opencode/src/tool/truncate.ts`): дефолт **2 000 строк / 50 KB** («что раньше»), настройка `tool_output: {max_lines, max_bytes}` в `opencode.json`. Обёртка тулзы применяет политику, если сама тулза не выставила `metadata.truncated`.
- **Preview + outputPath**: при обрезке полный текст → локальный tool-output store (хранение 7 дней), в контекст — превью + подсказка: «Use Grep to search the full content or Read with offset/limit».
- **Тулзы-специалисты формируют свой превью до общего полиса**: `read` (offset/limit + подсказка следующего offset), `grep`/`glob` (кап результатов + «сузьте запрос»), `shell` (**сохраняет хвост** и ставит truncated, чтобы полис не резал повторно).
- **Компактация**: summarization старых сообщений + verbatim recent-tail (`tail_turns`), `compaction.reserved: 4000` — буфер до переполнения.
- Известная проблема (v2, issue #62718): **generic truncation оставляет только head** — хвост (итоги, чек-листы SKILL.md, поля MCP в конце) не доходит до модели; правки требуют head+tail с диапазонами строк в маркере.

## Плюсы

- «Центральный бюджет + индивидуальные превью» — чистая архитектура (не каждая тулза решает за себя).
- Consistency: модель всегда получает одинаковый контракт (preview + path + truncated).
- Никакой тихой LLM-саммаризации по умолчанию — консервативно и предсказуемо («саммаризация — явный второй шаг»).
- Настройка потолков из коробки.

## Минусы

- Head-only generic truncation (теряется хвост) — задокументированная боль.
- Лимит в строках/байтах, не токенах.
- Док-ды `tool_output` долго были несдокументированы (PR #45238).

## Доказательства

- Документация, issues, разбор архитектуры ([dev.to: OpenCode Tool Calling Internals](https://dev.to/antonio_zhu_e726fd856cd86/opencode-tool-calling-internals-5gda)).

## Сравнение с multi-cli

| | OpenCode | multi-exec |
|---|----------|------------|
| Точка политики | рантайм-обёртка всех тулз | наш инструмент сам и есть «обёртка» |
| Дефолт | 2000 строк/50KB → preview+path | spill всегда; inline — метаданные (+tail) |
| Хвост | shell сохраняет хвост, generic — head | tail только для ошибок/по конфигу |
| Настройка | `tool_output.max_*` | `multi-cli.json` (tail_lines, truncate_line) |

**Что взять:** подсказку-инструкцию в маркере обрезки («grep this file / read with offset») — у нас `hint` это делает, но не для spill-путей; head+tail политику; единый контракт truncated-вывода.

**Источники:** [issue #62718](https://github.com/anomalyco/opencode/issues/62718) · [PR #45238](https://github.com/anomalyco/opencode/pull/45238) · [dev.to internals](https://dev.to/antonio_zhu_e726fd856cd86/opencode-tool-calling-internals-5gda) · [tekonline setup guide](https://www.tekonline.com.au/how-we-set-up-opencode-to-be-actually-useful-a-practical-guide/)

## Кодовый разбор (декабрь 2026, исходники `anomalyco/opencode`, TypeScript/Effect)

Клон `.rivals-src/opencode`; найден и разобран `packages/core/src/tool-output.ts` (241 строка):
- **`ToolOutput`-сервис:** `MAX_LINES = 2_000`, `MAX_BYTES = 50 * 1024` (50 KiB), **`RETENTION = 7 дней`**, каталог `tool-output/tool_<id>` — код карточки подтверждён байт в байт.
- `truncate(result)` — обрезка по обоим лимитам; **`save(bytes) → path`** — то, что модель не может получить инлайн, пишется в retained-файл и возвращается **путём**; `cleanup()` — FileRetention-свипер.
- **Настраиваемость:** `Editor.configure({maxLines, maxBytes})` + schema-конфиг `Config.ToolOutput {max_lines?, max_bytes?}` (effect Schema, PositiveInt).
- Уже обрезанный результат не трогается повторно: `result.metadata?.truncated !== undefined → return` (идемпотентность).
- Отдельно: `packages/tui/src/util/collapse-tool-output.ts` — свёртка в TUI; `session-ui/.../shell-output-machine.ts` — state-machine оболочка shell-вывода.

**Что в multi-cli:** идемпотентная обрезка (не перечитывать обрезанное — наш `processing.state`), retention 7 дней = `keep_days`, dual-cap (строки+байты) → cap-классы (01), schema-конфиг валидируется (наш deep-merge).

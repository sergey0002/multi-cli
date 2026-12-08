# Anthropic context API — server-side context editing, clearing, tool search

**Слой:** 2 (context management на уровне API). **Документы:** [context management](https://claude.com/resources/articles/context-management?s=08), [manage tool context](https://platform.claude.com/docs/en/agents-and-tools/tool-use/manage-tool-context), [writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents).

## Технологии

| Возможность | Что делает | Дефолты/параметры |
|-------------|------------|-------------------|
| **Context editing** (`clear_tool_uses_20250919`) | Серверная вычистка старых tool_use/tool_result пар до входа в модель | trigger 100K токенов, keep 3 пары, `clear_at_least`, `exclude_tools`, `clear_tool_inputs` |
| **Tool-result clearing** | Старый `tool_result` → короткий плейсхолдер; `tool_use` остаётся (агент помнит вызов) | «одна из самых безопасных форм компактации» |
| **clear_thinking** | Чистка thinking-блоков прошлых турнов | keep N / all |
| **Compaction** (`compact_20260112`) | Автосаммаризация истории на пороге | min 50K, threshold 150K |
| **Memory tool** | Файловая память вне окна (create/read/update/delete) | + context editing вместе: +39% качества |
| **Tool search / defer_loading** | Схемы тулз грузятся по запросу | стартовый контекст 77K → 8.7K; MCP-accuracy 49%→74% (Opus 4) |
| **Programmatic tool calling** | Цепочка тулз одним код-блоком в sandbox — промежуточные результаты **не в историю** | — |
| **concise/detailed** (рекомендация) | `response_format` enum в своих тулзах | concise = ~⅓ токенов |

## Результаты (vendor research)

- **−84% токенов** на 100-турновом web-search eval;
- **+29%** качества с context editing, **+39%** + memory tool;
- Осторожность: очистка **инвалидирует prompt cache** → чистить редко и пачками (`clear_at_least`), не каждый турн.

## Плюсы

- Решение «на провайдере»: клиент сохраняет полную историю, экономия до входа в модель (счёт).
- Точные параметры под тюнинг под свой паттерн использования.
- Программный вызов тулинга — радикально меньше round-trips (прямой аналог нашего батчинга, но на уровне API).

## Минусы

- Привязка к Anthropic API (не переносимо на произвольный харнесс).
- Lossy по дизайну (саммаризация/очистка).
- Cache-invalidation как скрытая цена.

## Сравнение с multi-cli

Мы работаем **ниже** этого слоя (вывод команд до попадания в историю) и **дополняем** его: чем меньше мусора на входе в историю, тем меньше нужно чистить. Батчинг multi-exec — наш эквивалент programmatic tool calling для shell.

**Что взять:** (1) подсказки-протоколы `concise/detailed` как `--detail` флаг; (2) правило «чистить пачками, не турнами» для будущей компактации; (3) tool-result clearing как идею для spill: через N турнов заменять старые `stdout.path` на `[cleared: id, sha256]` в архиве (пока вне scope, но путь для `errlog`-стиля).

**Источники:** [claude.com context management](https://claude.com/resources/articles/context-management?s=08) · [platform docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/manage-tool-context) · [writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents) · [cookbook](https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools)

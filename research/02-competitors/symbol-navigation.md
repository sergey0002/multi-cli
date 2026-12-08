# Символьная навигация: Serena, token-savior, code-review-graph

**Слой:** 3 (reads — навигация по символам вместо чтения файлов).

Вместо «grep → cat → листать» агент получает **символ-уровневые** запросы: найти определение, найти вызывающие, заменить тело символа. Это закрывает 19% промптов «понять существующий код» и фазу «read/search» траекторий ([01](../01-commands-statistics.md)).

## Serena ([oraios/serena](https://github.com/oraios/serena))

- **Технологии:** MCP-тулзы поверх **LSP-серверов** для 40+ языков: `find_symbol`, `find_referencing_symbols`, `replace_symbol_body`, `get_symbols_overview` и т.д.
- **Плюсы:** точность LSP (перегрузки, scope), навигация «по коду», а не по тексту; замена тела символа — структурная правка.
- **Минусы:** нужен работающий LSP на каждый язык/проект; тяжелее запуск; evidence — механизм + anecdotal (обзоры: «no neutral number»).
- **Что взять:** концепт `--read symbols` для нашего `--read` (MVP: overview-режим списка `path:line kind name`).

## token-savior

- **Технологии:** MCP с **символьным индексом + памятью**.
- **Доказательство:** **−43% токенов** на независимом head-to-head (ComputingForGeeks, 1 репо, Claude Code + Sonnet 4.5, baseline 284K токенов) — **лучший результат среди протестированных** ([balazscsorba](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)).
- **Минусы:** один репозиторий — тонкая база; MCP-зависимость.

## code-review-graph

- Граф-подход (blast radius / связи).
- **Доказательство:** **−5%** на маленьком репо — «граф перекрывает выгоду накладными расходами» (там же). Полезен на больших репо.

## Общие выводы для multi-cli

| Приём | Экономия | Зрелость |
|-------|----------|----------|
| LSP-символы (Serena) | высокая (механизм) | production |
| Символьный индекс (token-savior) | −43% сессии | production, узкие бенчи |
| Граф (code-review-graph) | −5% на малом | зависит от размера репо |

**Рекомендация для нас:** не строить LSP-сервер (вне scope), но взять **symbolic overview как режим вывода** — дешёвый эквивалент того же выигрыша: сначала `path:line сигнатуры`, тела — точечно через `--read`.

**Источники:** [Serena](https://github.com/oraios/serena) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)

## Кодовый разбор (декабрь 2026, исходники `oraios/serena`, Python)

Клон `.rivals-src/serena`; разобраны README (How Serena Works) и `src/serena/tools/*`.

- **MCP-сервер + абстракция LSP**: два бэкенда — **open-source language servers (по умолчанию, 40+ языков)** или платный JetBrains-плагин с его code-analysis; `ls_manager.py`, `lsp/` — менеджер языковых серверов на проект.
- **Инструменты по слоям** (`src/serena/tools/`): `symbol_tools.py` (семантика: найти символ, его окружение, references), `file_tools.py`, `query_project_tools.py` (поиск по проекту), `code_editor.py` (редактирование через LSP), `memory_tools.py` (память между сессиями), `cmd_tools/repl_tools/workflow_tools` — «агент действует как разработчик в IDE».
- Работает **без своего контекста**: LLM оркестрирует вызовы, Serena даёт точность IDE на больших репо.

**Что в multi-cli:** наш `--symbols` MVP (06.4) — упрощённая альтернатива LSP (rg-паттерны по `def|class|fn`); Serena — «что было бы, если тянуть tree-sitter/LSP»: остаётся вне zero-deps (P3), но её `find_symbol` — ориентир для формата вывода `--read signatures` (имя, тип, строка, span).

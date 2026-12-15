# 02. Конкуренты и аналоги: детальные карточки + сравнение с multi-cli

> **Архивный снимок (декабрь 2026).** Утверждения «у multi-cli нет процессоров/хуков/метрик/дедупа» относятся к версии до плагинов; см. баннер в [../README.md](../README.md).

> **Актуальность ссылок (проверено 2026-12-06, при установке кода — см. [05](../05-rivals-code-study.md)):** `Winterrx/token-saver` → **ppgranger/token-saver**; `winterrx/rtk` → **rtk-ai/rtk**; `computalis/headroom` → **headroomlabs-ai/headroom**; `Paritok/token-slim` → **nuoyazhizhou/tokenslim**; `computalis/computalis` и `DanielSaric/sqz` — **удалены**; PyPI `rtk`/`headroom` — **чужие пакеты** (не наши конкуренты).

## Как читать карточки

Каждый файл: **слой** (какие отходы атакует) → **технологии** → **как работает** → **плюсы/минусы** → **доказательства** (first-party / independent / research) → **что взять в multi-cli**.

## Карта слоёв (4 типа отходов, по [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents))

```
┌──────────────────────────────────────────────────────────────────┐
│ 1. CLI OUTPUT     rtk, Token-Saver, sqz, Snip, trimhook,        │ ← наш основной слой
│                   context-mode, lean-ctx, Tamp                  │   (multi-exec/multi-search)
├──────────────────────────────────────────────────────────────────┤
│ 2. CONTEXT        Headroom, tokenslim, Paritok, LLMLingua,       │
│                   Anthropic context editing/clearing            │
├──────────────────────────────────────────────────────────────────┤
│ 3. REPO INDEXING  Aider repo-map, Code Context Engine, Serena,   │
│                   Repomix/gitingest/code2prompt, Context7       │
├──────────────────────────────────────────────────────────────────┤
│ 4. EVIDENCE       Squeez (peer-reviewed extraction),            │
│    EXTRACTION     BM25-переранжирование (частично = наш search)  │
└──────────────────────────────────────────────────────────────────┘
        Харнесс-интеграция: Claude Code / Codex / Gemini CLI / OpenCode (слой truncation+compaction)
        Научная база ACI: SWE-agent
```

## Сводная таблица

| Инструмент | Слой | Подход | Зависимости/интеграция | Обратимость | Доказательства | Файл |
|------------|------|--------|------------------------|-------------|----------------|------|
| **multi-cli (наш)** | 1+4 | Батч N команд → JSON-Lines, spill+sha256, tree+BM25 поиск | bash+python3+rg, без hook-интеграции | spill = полный вывод | 100% тесты, но нет замеров экономии | — |
| **rtk** | 1 | CLI-proxy: PreToolUse-хук переписывает команды, YAML-фильтры | Rust binary, хуки 18 агентов | `rtk bypass` | first-party 60–90%; **independent −48%** (126K cmd), ~3.7% spend | [rtk.md](rtk.md) |
| **Token-Saver** | 1 | 36 content-aware процессоров (git/pytest/npm/…) + ratio-gate + recovery | плагин Claude Code/Antigravity | исходный возврат при ratio-gate | first-party, CI-ratchet на бейзлайнах | [token-saver.md](token-saver.md) |
| **agentgrep** | 1+3 | Прокси-раннер: drain-then-decide, shims rg/git/pytest, tee-recovery, MCP-индекс | Rust, CLI/MCP | `--raw` + tee-файлы | first-party: parity-гейты + ≥60% savings gate | [agentgrep.md](agentgrep.md) |
| **sqz** | 1 | Пер-командные форматтеры + **dedup-референсы (13 токенов)** + safe-mode | Rust, MCP-прокси, хуки 4 клиентов | `sqz expand` byte-exact | first-party (24.7% avg на реальной сессии) | [sqz.md](sqz.md) |
| **Snip** | 1 | Детерминированные YAML-фильтры на 100+ команд | локальный, без LLM | partial | first-party, мало independent | [snip.md](snip.md) |
| **trimhook** | 1 | PostToolUse: head 60% + tail 40% + spill-путь в маркере | плагин CC/Codex | полный spill | first-party (131 сессия: −6% при cap 8K) | [trimhook.md](trimhook.md) |
| **context-mode** | 1→4 | Вывод → sandbox + **SQLite FTS5/BM25**, агент ищет по нему | Elastic License 2.0 | да (индекс) | first-party + independent 20–98% | [context-mode.md](context-mode.md) |
| **Headroom** | 2 | Типизированное сжатие (code/JSON/prose), ONNX-модель, proxy/MCP/lib | Python lib, 261MB модель | да (референсы) | first-party 21–57% сессии, 90%+ JSON | [headroom.md](headroom.md) |
| **tokenslim** | 2 | Композиция: truncate+compact history+cache+LLMLingua-style | Python lib, 0 deps | частично | first-party + fact-recall тесты | [tokenslim.md](tokenslim.md) |
| **Tamp** | 2 | Прокси запросов/ответов | прокси | частично | first-party whitepaper 52.6% input | [tamp-squeez.md](tamp-squeez.md) |
| **Squeez** | 4 | Evidence extraction из tool output | research/библиотека | partial | **research: recall 0.86, F1 0.80, −92%** (11K) | [tamp-squeez.md](tamp-squeez.md) |
| **Paritok** | 2 | Tool-schema filtering + 4B LoRA-компрессор + history summarization | production gateway | нет | research (arXiv): −21–57K/турн schema, 86.5% solve @ −25.7% | [paritok.md](paritok.md) |
| **lean-ctx** | 1+3 | 10 режимов чтения файла (map/signatures/full) + паттерны для 95 команд | Rust binary + MCP | кэш-повтор −97% | first-party (533K→8K в map-режиме) | [lean-ctx.md](lean-ctx.md) |
| **Code Context Engine** | 3 | Tree-sitter индекс репо вместо повторных чтений | MCP server | n/a | first-party −94% на 20 запросах (узкий бенч) | [code-context-engine.md](code-context-engine.md) |
| **Serena / token-savior / code-review-graph** | 3 | Символьная навигация (LSP) вместо cat/grep | MCP | n/a | independent: token-savior −43% сессии | [symbol-navigation.md](symbol-navigation.md) |
| **Repomix / gitingest / code2prompt** | 3 | Дамп репо в один промпт (± tree-sitter compress) | CLI | n/a | independent замеры на 60 репо | [repo-to-prompt.md](repo-to-prompt.md) |
| **Aider repo-map** | 3 | tree-sitter + PageRank, карта символов в 1–4K токенов | внутри Aider | n/a | research-proven в продукте (43K★) | [aider-repo-map.md](aider-repo-map.md) |
| **Claude Code** | харнесс | 30K inline / spill+preview / head-tail для ошибок, /compact, tool clearing, 25K MCP cap | встроено | да (файлы) | официальная документация | [claude-code.md](claude-code.md) |
| **OpenAI Codex CLI** | харнесс | 256 строк/10KiB head+tail (обсуждается переход на токены), `tool_output_token_limit` | встроено | маркер с оригиналом | GitHub issues (независимая критика) | [codex-cli.md](codex-cli.md) |
| **Gemini CLI** | харнесс | 40K символов + distillation-саммаризация 10K токенов | встроено | spill-путь | документация/issue | [gemini-cli.md](gemini-cli.md) |
| **OpenCode** | харнесс | централизованный `Truncate.output`: 2000 строк/50KB, preview+path; compaction | встроено | да (tool-output store) | документация/issue | [opencode.md](opencode.md) |
| **SWE-agent (ACI)** | наука | Окно 100 строк, cap 50 совпадений, collapse истории >5 турнов, линтер-гарды | исследование | n/a | **research (NeurIPS)**: +10.7 п.п. resolve | [swe-agent-aci.md](swe-agent-aci.md) |
| **LLMLingua / LongLLMLingua** | 2 | Perplexity-удаление токенов малой моделью | research lib | нет | **research (EMNLP)**: 20× при −1.5 п.п. | [llmlingua.md](llmlingua.md) |
| **Anthropic context API** | 2 | context editing (clear_tool_uses), tool-result clearing, tool search, programmatic tool calling | API beta | частично | vendor research: −84% токенов, +29–39% качества | [anthropic-context-api.md](anthropic-context-api.md) |
| **Context7** | 3 | Актуальная документация по версиям вместо галлюцинаций/лишних поисков | MCP (2 туза = 1.8K токенов) | n/a | механизм, без чисел | [context7.md](context7.md) |

## Что выигрывает/проигрывает multi-cli

**Выигрывает:**
- **Батчинг** — конкуренты (rtk, sqz, trimhook) сжимают вывод *одной* команды; мы даём N команд/чтений **одним tool call** → экономия на overhead тулзы (10.8 вызовов/запрос у агентов в среднем).
- **Stateless spill + sha256** — как и у лучших (preview + path), плюс контроль целостности.
- **BM25-реранк + дерево** — наш search уже делает lite-версию evidence extraction (как Squeez/context-mode), только на файлах-матчах.
- **Zero deps, детерминизм, exit codes, hints, errlog** — соответствует best practices Anthropic (errors as prompts).

**Проигрывает (закрывается в [03](../03-gaps-and-recommendations.md)):**
1. Нет content-aware процессоров (git/pytest/ruff/…) — есть только tail-эвристика.
2. Нет strip ANSI/шума/прогресса.
3. Нет inline-превью (critical lines / head+tail) — только метаданные, агент обязан читать spill.
4. Нет dedup/референсов повторных выводов.
5. Нет метрик экономии (tokens saved / gain) и рatchet-тестов качества.
6. Нет hook/MCP-интеграции — работаем только по явному вызову.
7. Нет оценки токенов в `_meta`.

> **Кодовый разбор (декабрь 2026):** исходники конкурентов скопированы в песочницу (`references/rivals/`, один каталог на проект, commit-хеши — в [02b](SOURCES.md); ранее — `.rivals-src/`), 4 установлены как пакеты (`.venv-rivals/`) и разобраны — в карточках появился раздел **«Кодовый разбор»** (token-saver, rtk, headroom, paritok, tokenslim, sqz, snip, trimhook, context-mode, lean-ctx, tamp, aider, SWE-agent, repomix, llmlingua, serena, codex, gemini-cli, opencode, agentgrep [новая карточка], claude-code [подтверждено: исходников нет]). Сводная таблица заимствований в [research/05](../05-rivals-code-study.md) §9; недостающие репо и релоцы — §0.

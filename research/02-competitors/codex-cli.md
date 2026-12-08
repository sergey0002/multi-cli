# OpenAI Codex CLI — обрезка вывода по лимитам тулз (и её известные боли)

**Слой:** харнесс. **Репо:** [openai/codex](https://github.com/openai/codex).

## Технологии

- Инструменты харнесса: `exec_command` / `write_stdin` / `apply_patch` (топ-3 = 85.3% вызовов Codex в трейсе TraceLab, [3](https://tracelab.cs.washington.edu/paper.pdf)).
- **Обрезка вывода** (`codex-rs/core/src/context_manager/truncate.rs`): жёсткий лимит **256 строк ИЛИ 10 KiB** (что раньше), стратегия **head+tail: первые 128 + последние 128 строк** (с v0.24.0, август 2025); с v0.54/0.56 распространено и на MCP-тулзы.
- `tool_output_token_limit` — настраиваемый потолок (в некоторых обвязках поднимают до 30 000).
- **apply_patch** — правки единым unified-diff патчем: минимальные токены на запись (не переписывание файла).
- Маркер обрезки: `Warning: truncated output (original token count: …)` + число строк (по описаниям разных версий).

## Плюсы

- Head+tail сохраняет и начало, и **итог** (summary тестов/сборки в конце).
- Токен-лимит настраивается одним параметром для всех тулз.
- `apply_patch` — продакшн-стандарт дифф-правок.

## Минусы (по GitHub-issue и обзорам)

- **Строки ≠ токены**: 256 коротких строк (~1–2K tok) vs 100 длинных (~10K+); лимит не коррелирует с давлением контекста ([issue #6426](https://github.com/openai/codex/issues/6426)).
- Head+tail теряет **середину** — часто там самое важное (ошибка в середине лога).
- Порождает избыточные последовательные вызовы (агент обходит лимит многократными чтениями).
- Расширение обрезки на MCP (v0.56) ухудшило MCP-опыт (по issue).

## Доказательства

- Документация/issues + независимая сводка лимитов по фреймворкам ([latenteval: tool output truncation](https://latenteval.ai/research/tool-output-truncation)).

## Сравнение с multi-cli

| | Codex | multi-exec |
|---|-------|------------|
| Единица лимита | строки/байты | строки хвоста (`tail_lines_*`) + обрезка строки (`truncate_line`) |
| Стратегия | head+tail (без файла) | spill (файл всегда) + tail при ошибке |
| Правки | apply_patch (патчи) | валидация правок батчем (git apply --check) — возможна |

**Что взять:** токен-ориентированный потолок вместо строк; head+tail превью; признание «строки ≠ токены» в конфиге.

**Источники:** [issue #6426](https://github.com/openai/codex/issues/6426) · [latenteval](https://latenteval.ai/research/tool-output-truncation) · [tool-result truncation (dev.to)](https://dev.to/gabrielanhaia/tool-result-truncation-the-silent-bug-that-makes-agents-lie-3epe)

## Кодовый разбор (декабрь 2026, исходники `openai/codex`, Rust)

Клон `.rivals-src/codex` (shallow); релевантные места:
- **`config_toml.rs:355` / `config/mod.rs:1022`: `tool_output_token_limit: Option<usize>`** — подтверждено в коде: лимит вывода тулзы задаётся **токенами**, опционально (обсуждаемый переход «строки → токены» из issues уже в конфиге).
- **Compaction-механика:** `compact.rs`, `compact_remote_v2.rs` — `truncate_message_text_to_token_budget(max_tokens)`, `truncate_retained_messages(...)`, `truncate_retained_messages_for_remote_compaction`; `compact_remote_history.rs`: при переполнении — payload заменяется на **«Output exceeded the available model context and was truncated»** (явная заглушка вместо тихой потери); `guardian_conversation_history_max_output_tokens` — guardian-лимит истории.
- `agents_md.rs`: `project_doc_max_bytes` — oversize AGENTS.md **обрезается**, но «size policy unchanged; reject oversized thread input rather than truncate» — входные данные отклоняются, а не режутся молча (для thread input).
- `truncate_annotated_text` (codex_context_fragments) — бюджет-обрезка с сохранением аннотаций.

**Что в multi-cli:** token-based cap (не строки) — наш `bytes/4` подтверждён; «трата явной заглушкой вместо тихой обрезки» = наш omitted-маркер; конфиг — единственный источник лимитов.

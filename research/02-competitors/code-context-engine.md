# Code Context Engine (CCE) — индекс репозитория вместо повторных чтений

**Слой:** 3 (repo indexing) + 1 (output compression-правила). **Репо:** [elara-labs/code-context-engine](https://github.com/elara-labs/code-context-engine) · **Язык:** Python 3.11+, MIT, локальный MCP-сервер (PyPI, `cce`).

## Технологии (по коду, клон `.rivals-src/code-context-engine`)

**Индексация** (`indexer/`): `chunker.py` — tree-sitter-чанки (функции/классы/модули; AST для Python/JS/TS/PHP/Go/Rust/Java, line-based fallback для Markdown/YAML/JSON); `embedder.py` + `embedding_cache.py` — локальные вектора в SQLite; `git_hooks.py`/`watcher.py` — инкрементальная свежесть (<1 с); **`secrets.py` — в индекс не попадают секреты**; `manifest.py` — состояние индекса.

**Поиск** (`retrieval/`): гибрид **vector + FTS BM25 + Reciprocal Rank Fusion (`_RRF_K = 60`)** + `ConfidenceScorer`: similarity 50% + keyword 30% + **recency 20% (экспоненциальный распад по modified_ts)**; `QueryParser` классифицирует intent запроса (найти функцию/определение/…). Graph expansion по рёбам CALLS/IMPORTS → связанные файлы.

**Сжатие** (`compression/output_rules.py`) — 4 уровня стиля ответов агента: `off/lite/standard/max` (0/25/70/80% advertised): убрать filler/hedging/pleasantries → «drop articles, fragments, short synonyms»; **`_CODE_RULES` на всех уровнях**: только diff с ±3 строками, никогда не переписывать целые файлы, не эхалить неизменённый код; **«Code blocks, paths, commands, URLs, errors: NEVER compress»**; security-предупреждения — полная ясность. Честность оценок: `ESTIMATED_AVG_REPLY_TOKENS=500` — **оценка с footnotes, а не замер** (MCP не видит ответ модели).

**Прочее:** `memory/` — `record_decision`/`session_recall` (решения переживают сессию); `pricing.py` — прайс моделей для `cce savings`; `resource_governor`, dashboard, git-хуки при `cce init` + запись output-правил в CLAUDE.md/AGENTS.md (правила действуют на всю сессию).

## Замеры (first-party, FastAPI-репо)

Retrieval 94% (83 681 → 4 927 токенов/запрос), + compression 89% (→ 523), combined 99.4%; Recall@10 = 0.90 (9/10, промах — кросс-файловые запросы → fallback к обычному чтению).

## Плюсы

- Локально, MIT, без обязательного Ollama (LLM-саммаризация опциональна).
- RRF + recency-confidence — та же формула, что у context-mode (k=60), — стандарт индустрии.
- Секреты не индексируются; оценки сбережений подписаны как оценки.

## Минусы

- Требует индекса/эмбеддингов (не zero-deps: tree-sitter + вектора).
- Работает на **чтениях репо**, не на выводе команд — наш слой 1 не заменяет.
- first-party бенч на одном репо; recall 0.90 — есть зона фолбэка.

## Что взять в multi-cli

- **Confidence-формула** (sim/keyword/recency) — если будем ранжировать `multi-search --results` (plan 03, P2).
- **«Code/paths/commands NEVER compress»** — ещё одно независимое подтверждение нашего safe-list (plan 01).
- **Оценки с явным дисклеймером** — класс evidence в README (plan 06.7).
- Секреты не попадают в индекс/dedup — правило `_index.jsonl` (plan 06.1).

**Источники:** [GitHub elara-labs/code-context-engine](https://github.com/elara-labs/code-context-engine) · [документация](https://elara-labs.github.io/code-context-engine/) · разбор кода — [research/05](../05-rivals-code-study.md).

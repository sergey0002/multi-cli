# sqz — контекст-компрессор с дедупликацией и безопасным режимом

**Слой:** 1 (CLI output) + дедуп across turns. **Репо:** [ojuschugh1/sqz](https://github.com/ojuschugh1/sqz). **Язык:** Rust, zero LLM calls.

## Технологии

- **Пер-командные форматтеры**: git, cargo, npm/pnpm/yarn/bun, pytest, ruff, mypy, go, docker ps/images, kubectl, terraform, gradle, maven, xcodebuild, adb logcat, dotnet, grep/rg, tree, curl и др. — состояние-машины парсеры для тестовых ранов (Rust/Go/Python/JS/JVM) → «только падения с assertion и file:line».
- **Дедупликация повторов**: вывод, уже бывший в контексте агента, возвращается **13-токеновым референсом** `§ref:…:L41-80§` вместо контента (кэш на диске, ключ — содержимое).
- **Safe mode**: stack traces, SQL-миграции, PEM-блоки, строки с креденшелами — **никогда** не сжимаются и **никак не кэшируются**.
- **JSON-процессор**: strip null/пустых/trace- и request-id, резка строк >500 символов, компактное кодирование, поддержка **TOON-формата**, маркер «как получить оригинал», `SQZ_LOSSLESS=1` — всё целиком.
- **`sqz expand`** — восстановление любого закэшированного вывода **byte-exact**.
- **sqz-mcp** — прокси между агентом и любым stdio MCP: сжимает tool results (dedup refs, safe-mode) и **сжимает описания самой тулзы** (tools/list перестаёт есть контекст); инжектит тулзу `sqz_expand`.
- Интеграция: хуки на прозрачных клиентах (Claude Code, Gemini CLI, Copilot CLI, OpenCode) переписывают shell-команды; на advisory-клиентах агенту предписано пайплайнить через `sqz compress`.

## Плюсы

- **Единственный из наших конкурентов с byte-exact обратной дорогой** — снимает главный страх lossy-сжатия (агент может вернуть оригинал).
- **Дедуп повторов** — отдельный источник экономии: повторный `git status`, повторное чтение того же диапазона, повторный прогон тестов = −78…89% на этих вызовах (первый в списке решений, критичный для multi-turn).
- Safe-mode для stack traces/миграций прямым текстом закрывает «агент врёт из-за обрезки» ([2607.12161](https://arxiv.org/html/2607.12161)).
- MCP-прокси атакует и prefix-слой (описания тулз).
- Без LLM, локально.

## Минусы

- Данные first-party; independent-замеров нет.
- Средняя экономия у автора на реальной сессии **24.7%** — скромнее заголовков конкурентов (честно: зависит от доли повторов/JSON).
- Новый/малоизвестный проект, хвост команд растёт постепенно.
- Кэширование повторов требует дискового состояния → уже не полностью stateless (у нас stateless — отдельное преимущество для воспроизводимости).
- Rust-бинарь + хук-интеграция: для агентов вне списка клиентов — ручной пайплайн.

## Доказательства (first-party)

| Контент | До | После | Saved |
|---------|----|-------|-------|
| Повторные строки логов | 148 | 39 | 74% |
| Большой JSON-массив | 259 | 111 | 57% |
| JSON API ответ | 64 | 53 | 17% |
| Git diff | 61 | 54 | 11% |
| Проза/доки | 124 | 122 | 2% |
| Stack trace (safe) | 82 | 82 | **0%** (намеренно) |
| Повторный git status | 166 | 37 | **78%** |
| L41-80 файла, читанного раньше | 260 | 35 | **87%** |
| Тот же cargo test без изменений | 366 | 39 | **89%** |

Сессия автора: 3 003 компрессии, 178 442 токена saved (24.7% avg).

## Сравнение с multi-cli

| | sqz | multi-cli |
|---|-----|-----------|
| Дедуп повторов | ✅ 13-tok refs | ❌ |
| Раскрытие | `expand` byte-exact | spill-файлы (полный вывод), sha256 |
| Safe-mode | stack/migrations/secrets | ❌ (нет понимания контента) |
| Интеграция | хуки + MCP | обёртки, явный вызов |
| Батчинг | ❌ | ✅ |

**Что взять:** дедуп-референсы для spill («stdout идентичен прошлому id=…»), safe-список типов (trace/migration/PEM → не трогать), JSON-процессор (strip null/ids, `jq -c`), идею `expand` как `multi-exec --show id`.

**Источники:** [GitHub sqz](https://github.com/ojuschugh1/sqz) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)

## Кодовый разбор (декабрь 2026, исходники `ojuschugh1/sqz`, Rust)

Клон `.rivals-src/sqz` — **74 637 строк** (`sqz_engine`, `sqz`, `sqz-mcp`, `sqz-wasm`): один из крупнейших прямых конкурентов. Разобраны `sqz_engine/src/{stages,cache_manager,shell_scan,tool_hooks,session_store}` и README.

**Тройная репрезентация повторов** (`cache_manager.rs`) — три типа референсов:
- byte-identical → **`§ref:HASH§` (~13 токенов)**, персистентный SHA-256-кэш через сессии;
- диапазон уже прочитанного файла → **`§ref:HASH:L40-80§`**;
- перечитывание после маленькой правки → **дифф: изменённые строки + по одной неизменной** (edits, разбросанные по файлу → полный текст).
- **TTL-окно**: референс жив, пока оригинал в контексте (30 мин, `SQZ_REF_TTL_SECS`, сброс на compaction); слишком маленький вывод → снова полный (референс не бьёт по размеру).
- Их честный замер (92 сессии Claude): whole-file re-read — **1 из 542 чтений**, line-range — 8.4% → реальные повторы = **командный вывод, диапазоны строк, файл после правки** (у каждого свой ref-тип).

**Safe mode** (6): stack trace (заголовок+кадры), SQL DDL в начале строки, PEM, credential-строки (`key=value` с секретным ключом) → проходят **без изменений в любом размере**, только ANSI strip, **никогда не кэшируются**; форматтер может суммировать вокруг trace только если сохраняет каждую строку абзаца с ним; вывод, лишь **упоминающий** password/key/migration → сжимается, но **не кэшируется** (ничего lossy не теряется без expand). Паника стадии → ввод неизменён + строка в stderr + exit сохранён.

**JSON-пайплайн** (5): drop `trace_id/debug_info/metadata.internal_id` → strip nulls → flatten dotted keys → строки >500 обрезаются → массивы >32000 → leading items → bookkeeping-поля (`__v`, `etag`, `request_id`, `correlation_id`, пустые string/array/object на любой глубине) → **TOON** (lossless); хвост `[full output: sqz expand <prefix>]`; `SQZ_LOSSLESS=1` — ничего lossy (кроме ANSI), повторы всё равно `§ref:…§`.

**Shell-план** (`shell_scan.rs`, 1439 строк) — quote-aware анализ для PreToolUse-rewrite: `enum Skip {Unparsed, Background, StateChange, LongRunning, AlreadySqz, Empty, LineError}` — **отказ** для `cd/export/source` (state), фоновых задач, редакторов/пейджеров/REPL; ведущий `cd DIR &&` остаётся **вне** группы `{ cmd; } | sqz compress`.

**Стадии** (`stages.rs`): trait `CompressionStage::process(content, config)` c `enabled`-ноутом: keep_fields, strip_fields, condense (max_repeated_lines=3), strip_nulls, flatten, truncate_strings…; **table compactor** (padding → 2 пробела, строгий детект: indent/code/YAML/JSON не совпадают); **structural summaries API** (imports/signatures/call graph) — в hook-пути НЕ подключена (источник отдаётся целиком — честность).

**Конфиг/хранилище:** пресеты `~/.sqz/presets/default.toml` (per-stage enabled, `budget.default_window_size=200000`, `warning_threshold=0.70`); **одна SQLite на всё** (`~/.sqz/sessions.db`, `SQZ_DB_PATH` per-project); `sqz gain` — недельный bar-chart (24.7% avg / 3003 сжатия); quality-benchmark: **100% agent-critical facts**, 0% на source/stack/credentials.

**Что взяли в plan:** range-референсы + TTL-окно в dedup (06.1), «lossy + секрет → не индексировать» (safe-list/dedup), расширенный JSON-список полей + `--lossless` (01 generic), enum-причины отказа от rewrite (01 pre), per-stage enabled пресет (formats §4).

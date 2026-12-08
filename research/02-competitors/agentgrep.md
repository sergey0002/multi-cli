# agentgrep — консервативный локальный прокси-раннер команд для агентов

**Слой:** 1 (CLI output) + 3 (indexed search). **Репо:** [winterrx/agentgrep](https://github.com/winterrx/agentgrep) · **Язык:** Rust (`Cargo.toml`, без pyproject — не ставится через pip; исходники в `.rivals-src/agentgrep`).

## Технологии (по коду и README)

- **Прокси-модель:** перехват команд → drain-then-decide: сначала полностью собираются сырой stdout/stderr/exit, **потом** решается, безопасно ли сжимать; лимит capture объявлен; `--raw` — точный режим.
- **Parser tiers:** сначала high-confidence семейства команд, отказ от небезопасных shell-форм, **fallback на настоящий инструмент** для неподдерживаемого.
- **Рендереры:** малый вывод — точный; большой — только при наличии консервативного рендерера для семьи.
- **Shims** (`shims.rs`): rg/grep/find/ls/cat/head/tail/sed/git/pytest/cargo/go/npm/ruff/mypy — проксируемые команды; `line_read.rs` — `file_slice` (оконное чтение) и `wc_lines`.
- **`git_compact.rs` (584 строки):** `status` → porcelain-группировка (`compact_porcelain_status`, `push_status_group` с лимитами), `log` → `compact_log_output` (с учётом пользовательских `--format`), **`compact_patch`** — hunk-based компактный патч, `truncate_chars` по ширине, сохранение git-глобалов (`status_porcelain_command_preserves_git_globals`).
- **Tee-recovery:** полный сырой stdout — в `~/.agentgrep/tee/<project>/` для обрезанного вывода; **stderr — byte-for-byte**.
- **Trace/gain:** записывают **метаданные команд без содержимого вывода** (privacy); trace-replay импортирует сессии Codex и ранжирует семейства команд для бенчей.
- **Фильтры файлов** (`filters.rs`): `is_excluded_path` (ignored/vendor/build), `is_lockfile`, `is_text_file` — для repo-map/direct search.
- **MCP-сервер** (`mcp.rs`, 1 149 строк) + `code_intel.rs` (719) + `repo_map.rs` — индексированный режим поверх прокси.
- **Бенч** (`bench.rs`): raw/proxy/indexed/codedb; гейты — **raw exactness, exit-code parity, stderr parity, truncation visibility, ≥60% savings** на «достаточно большом» выводе; suites: `discovery`, `all`, `agent-dx`; `doctor` — отчёт о доступности `cargo llvm-cov`.

## Safety guarantees V1 (дословно)

Сохраняет exit codes, stderr, errors, пути, номера строк, точные совпавшие строки, **явные уведомления об обрезке**; скрывает ignored/vendor/build; **не сжимает мутации git**.

## Плюсы

- Консервативный путь решения (drain → decide) — тот же курс, что наш fail-open, но с паритет-доказательствами на бенче.
- Паритет-гейты (exit/stderr/raw) — перенимаемая дисциплина: экономия невалидна без паритета.
- Privacy by design: метаданные без контента.
- Работает и как shim-набор, и как MCP/индекс — три режима из одного движка.

## Минусы

- Rust-бинарь (не zero-deps Python в нашем смысле); без pip-установки.
- Покрытие команд уже, чем у rtk/token-saver (рендереры только для «консервативных» семей).
- first-party evidence, независимого аудита нет.

## Что взять в multi-cli

- **Parитет-гейты бенча** (exit-code, stderr, raw exactness, видимость truncation) — в `multi-bench` (plan 06.6).
- **≥60% savings-гейт** только для большого вывода — порог валидности метрики.
- Метрики **без содержимого** вывода — правило `_metrics.jsonl` (plan 01).
- `file_slice`/`wc_lines` — подтверждение оконного чтения и подсчёта строк в `multi-read` (plan 03).

**Источники:** [GitHub winterrx/agentgrep](https://github.com/winterrx/agentgrep) · разбор кода — [research/05](../05-rivals-code-study.md) §4.

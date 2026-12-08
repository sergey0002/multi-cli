# Token-Saver — content-aware процессоры для Claude Code / Antigravity

**Слой:** 1 (CLI output). **Репо:** [ppgranger/token-saver](https://github.com/ppgranger/token-saver). **Сайт:** [ppgranger.github.io/token-saver](https://ppgranger.github.io/token-saver/).

## Технологии

- **36 специализированных процессоров**: git, pytest, jest, cargo, go, docker, kubernetes, terraform, pulumi, helm, ansible, aws, gcloud, npm/pip, ruff, eslint, tree, find, curl… + GenericProcessor fallback.
- **Приоритетная цепочка** `CompressionEngine`: первый процессор, чей `can_handle()` сработал, производит вывод; если не достигает min ratio — пробуется generic; иначе возвращается оригинал.
- **Ratio gate**: если результат не осмысленно меньше — исходный вывод (кроме redacted-секретов: редактирование всегда побеждает).
- **Critical-line recovery**: дифф сжатого и оригинала → «утёкшие» error-строки возвращаются под маркером `[token-saver] N error line(s) recovered`.
- **Quality contracts**: бейзлайны `tests/compression_baselines.json` + CI-ratchet (`test_compression_ratchet.py`) — ухудшение сжатия ломает сборку; `python3 scripts/audit_compression.py`, `token-saver benchmark '<command>'`.
- **Секреты**: редактируются всегда, возврат сырого запрещён даже если он меньше.
- Источник кода-файлов (`cat *.py`) проходит **без изменений** — «модели нужны точные данные».
- Интеграция: PostToolUse-хук Antigravity (`{"decision":"deny","reason":<compressed>}`) / плагин Claude Code; цепочки команд из нескольких сегментов сплитятся и обрабатываются отдельно.

## Плюсы

- **Детерминизм + верификация качества**: рatchet-тесты на конкретных сценариях — редчайшая дисциплина в этой нише (у большинства — только README-проценты).
- Явные «что НЕ сжимается» (cat, git status -s, tsc с редкими ошибками — 0% в бейзлайнах) — честность по умолчанию.
- Recovery критических строк закрывает главный риск truncation (потерянная строка ошибки).
- Локально, без LLM, без сети (кроме опциональной проверки релизов).

## Минусы

- Только Claude Code / Antigravity (не Codex/Gemini/OpenCode/терминальные обвязки).
- first-party evidence: независимого аудита пока нет ([computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)).
- Работает per-command, без дедупликации повторных выводов (нет «читали раньше»-референсов).
- Не считает токены для агента (нет gain-метрики в выводе).
- 36 процессоров = долгий хвост поддержки под новые версии тулинга.

## Доказательства (first-party, таблица с сайта)

| Команда | Raw | Compressed | Savings |
|---------|-----|------------|---------|
| git diff (5 файлов) | 2 270 tok | 546 | **76%** |
| git diff --stat (25 файлов) | 526 | 21 | **96%** |
| git log --oneline (50) | 568 | 117 | 79% |
| pytest (500 тестов, 2 fail) | 6 744 | 307 | **95%** |
| pytest (200 passed + warnings) | 3 543 | 80 | 98% |
| npm install (220 пакетов) | 3 843 | 4 | **99.9%** |
| cargo build (120 crates) | 934 | 21 | 98% |
| docker build (20 шагов) | 1 682 | 207 | 88% |
| curl прогресс (100 строк) | 2 122 | 0 | 100% |
| ruff (110 нарушений) | 1 475 | 186 | 87% |
| tree (350+ строк) | 1 840 | 136 | 93% |
| find *.py (205 результатов) | 1 294 | 217 | 75% |
| cat файла / git status -s | — | — | **0%** (осознанно) |

## Сравнение с multi-cli

Token-Saver — прямейший конкурент по философии (детерминированные процессоры + защита фактов), но:

| | Token-Saver | multi-cli |
|---|-------------|-----------|
| Точка врезки | hook после команды | вызов батчем ДО показа вывода |
| Инлайн-модель | сжатый текст команды | метаданные + spill-путь (+tail при ошибке) |
| Качество | CI-ratchet бейзлайны | 100% покрытие кода, но нет quality-бейзлайнов вывода |
| Охват команд | 36 процессоров | нет процессоров |
| Повторы | нет | нет |

**Что взять:** архитектуру цепочки процессоров `can_handle → ratio gate → critical-line recovery`, **рatchet-бейзлайны как тесты**, таблицу экономии как регрессионный контракт.

**Источники:** [GitHub](https://github.com/ppgranger/token-saver) · [сайт/бенчмарки](https://ppgranger.github.io/token-saver/) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)

## Кодовый разбор (декабрь 2026, установлен в `.venv-rivals`, Apache-2.0)

Установлен с `ppgranger/token-saver` v3.0.1; разобраны ~6.1K строк ядра + 36 процессоров. Дополняет карточку: точные механики.

**Устройство движка** (`src/engine.py`, `src/registry.py`):
- Приоритетные полосы процессоров: `10-19` переопределения, `20-29` core (git/test/build/lint), `30-49` семейства команд, `50-69` content-based, `999` generic (обязан быть ровно один, всегда последний). Первый `can_handle()` — выигрывает.
- **`handles_failure`**: при `exit≠0` процессор без этого флага **пропускается в пользу Generic** (`_select`) — причина падения живёт в «незнакомой» форме вывода; claim проверяется тестом `TestFailureHandling`. Определяют true: тесты/линтеры/компиляторы.
- **`critical.py`** — одно определение «нельзя молча выбросить» на все 36: два regex (CI-словарь с whole-words; CS: `E[A-Z]{3,}`, `SIG[A-Z]{3,}` без IGNORECASE — их баг: `Extracting` ловился и забивал cap). `_recover_critical` дописывает утёкшие строки: `[token-saver] N error line(s) recovered (M more omitted)`, cap `recover_critical_lines`=20; `handles_failure`-процессоры exempt.
- **`redacted_secrets()`** — exemption из ratio-gate/fail-open: откат вернул бы секрет в cleartext; `last_event["redacted"]` запрещает любой поздний fallback реанимировать оригинал.
- `wants_exit_code` — опциональный tie-breaker, когда маркеров fail в тексте нет; `chain_to`+`max_chain_depth`+visited — цепочки (git→diffstat); `min_input_length` — короткое не трогаем; no-op (`compressed==output`) = честный «сознательно не сжал».
- Generic-проход `clean()` **после** специализированного (ANSI, пустые строки), но без транкации.
- `last_event`: attempted/result processor, was_compressed, **is_mismatch** (обнаружение «процессор не подходит формату»), failure_fallback — content-free метаданные.

**Дифф git** (`processors/git.py`): lockfile-свотчи (`_LOCK_FILES`: package-lock/yarn.lock/pnpm-lock/poetry.lock/Pipfile.lock/Cargo.lock/composer.lock/Gemfile.lock → `(lockfile changed, N lines)`); адаптивный контекст: diff <200 строк → `max_context=min(cfg,1)`; детект name-only/name-stat и по команде, и по форме вывода; `compress_diff` — общий с gh.py, явные маркеры `... (truncated after N lines)`; status группируется по директориям с сохранением конфликт-секций.

**Тесты** (`test_output.py`, 900+ строк): state-машина секций FAILURES/warnings summary/short summary; `_truncate_traceback`; warnings → collapse **по типам**; coverage → отдельная компрессия; пропуск `platform/rootdir/configfile`-строк; `diagnostics()` — снапшот для сравнения повторных прогонов (delta «было N → стало M»).

**Политика оборачиваемости** (`command_policy.py`, 547 строк) — для rewrite-фазы: streaming (`tail -f`, `--watch`, `journalctl -f`, `docker logs -f`, `docker stats` без `--no-stream`, `compose up` без `-d`), интерактив (vim/ssh/`python -i`), незакешированный `|`, `sudo`, `env VAR=`, `<(`, многострочные cmd, recursion guard на собственный wrap, strip path-prefix (`/usr/bin/git`→`git`), `explain_decision()` — машиночитаемое «почему не сжал».

**Прочее:** `shell_syntax.py` — **quote-aware** сканер (`iter_unquoted`, `has_unquoted_background_operator`, `has_output_redirection`) точнее regex; `tracker.SavingsTracker` — SQLite: `record_saving/record_mismatch`, `get_processor_mismatches` (O3), session stats, prune; `hook_session.py` — SessionStart-хук со статистикой (и Python-guard 3.10+ с честным «compression is disabled»); `evaluation.QualityPolicy` — `max_tokens` + `min_savings_percent` + **`must_preserve` литералы** (репорт, не режет); `diagnostics()/delta` — сравнение повторных прогонов через sanitized-снапшоты (opt-in, оригиналы в shadow store).
